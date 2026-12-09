"""HTTP routes."""

import logging
import uuid
from typing import Annotated

import redis.asyncio as aioredis
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StringConstraints

from . import directus, models
from .config import Settings
from .directus import PostNotFound
from .icon_me import load_icon_references, run_icon_me
from .images import GenerationFailed, TemplateError
from .post_me import LINKEDIN_TEMPLATE, load_infographic, run_post_me
from .quota import QuotaExceeded, QuotaUnavailable, reserve
from .runs import list_runs, save_meta
from .security import ClientSecretMiddleware, client_ip



def _setup_logging() -> None:
    """Print the app's warnings (failed model calls, Directus errors) to the
    terminal, so problems that look alike to the caller can be told apart."""
    log = logging.getLogger("nopitools")
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)


class PostMeRequest(BaseModel):
    # Unknown fields are refused, so a removed or misspelled option fails loudly
    # instead of being ignored.
    model_config = ConfigDict(extra="forbid")

    post_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    # The infographic template, by name (see GET /post-me/assets). It brings
    # its own instructions and the accessories it requires.
    template: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class IconMeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variations: list[str]


def create_app(
    settings: Settings | None = None, redis=None, text_model=None, image_model=None, post_loader=None
) -> FastAPI:
    settings = settings or Settings()
    _setup_logging()
    # Visible from the start, so it's clear where templates go and outputs land.
    for name in ("templates", "output"):
        (settings.data_dir / name).mkdir(parents=True, exist_ok=True)
    app = FastAPI(
        title="Nopitools",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    # Checked first, before the body is read or any limit is touched.
    app.add_middleware(ClientSecretMiddleware, secret=settings.client_secret)
    app.state.settings = settings
    app.state.redis = redis or aioredis.from_url(settings.redis_url)
    # Real Gemini models are built on first use, so the app starts without a key.
    app.state.text_model = text_model
    app.state.image_model = image_model
    app.state.post_loader = post_loader

    # Setup problems are found before reserving, so they never cost units.
    def gemini():
        try:
            if app.state.text_model is None:
                app.state.text_model = models.text_model(settings)
            if app.state.image_model is None:
                app.state.image_model = models.image_model(settings)
        except Exception:
            raise HTTPException(500, "Gemini is not configured: check GEMINI_API_KEY, TEXT_MODEL and IMAGE_MODEL") from None
        return app.state.text_model, app.state.image_model

    def post_loader_or_fail():
        if app.state.post_loader is not None:
            return app.state.post_loader
        if not settings.directus_mcp_url:
            raise HTTPException(500, "Directus is not configured: set DIRECTUS_MCP_URL")
        return lambda post_id: directus.load_post(settings, post_id)

    @app.exception_handler(QuotaExceeded)
    async def quota_exceeded(_: Request, e: QuotaExceeded):
        return JSONResponse({"detail": str(e)}, status_code=429)

    @app.exception_handler(QuotaUnavailable)
    async def quota_unavailable(_: Request, e: QuotaUnavailable):
        return JSONResponse({"detail": str(e)}, status_code=503)

    @app.exception_handler(GenerationFailed)
    async def generation_failed(_: Request, e: GenerationFailed):
        return JSONResponse({"detail": str(e)}, status_code=502)

    @app.exception_handler(TemplateError)
    async def template_error(_: Request, e: TemplateError):
        return JSONResponse({"detail": str(e)}, status_code=500)

    @app.exception_handler(PostNotFound)
    async def post_not_found(_: Request, e: PostNotFound):
        return JSONResponse({"detail": "Post not found"}, status_code=404)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/icon-me")
    async def icon_me(request: Request, body: IconMeRequest) -> dict:
        # 1. Validate everything before spending any allowance.
        variations = [v.strip() for v in body.variations]
        if not variations or any(not v for v in variations):
            raise HTTPException(422, "Every variation needs a description")
        if len(variations) > settings.max_variations:
            raise HTTPException(422, f"At most {settings.max_variations} variations per request")
        if any(len(v) > settings.max_variation_chars for v in variations):
            raise HTTPException(422, f"Each variation can have at most {settings.max_variation_chars} characters")
        references = load_icon_references(settings.data_dir / "templates")
        text_model, image_model = gemini()

        # 2. Reserve one unit per icon.
        await reserve(app.state.redis, settings, client_ip(request), len(variations))

        # 3. Generate.
        out_dir = settings.data_dir / "output" / "icon-me" / uuid.uuid4().hex[:12]
        paths = await run_icon_me(text_model, image_model, references, variations, out_dir, settings)
        files = [str(p.relative_to(settings.data_dir)) for p in paths]
        save_meta(out_dir, {"variations": variations, "files": files})
        return {"files": files}

    @app.get("/icon-me")
    def list_icon_runs(limit: Annotated[int, Query(ge=1, le=200)] = 50) -> dict:
        return {"runs": list_runs(settings.data_dir / "output" / "icon-me", limit)}

    @app.post("/post-me")
    async def post_me(request: Request, body: PostMeRequest) -> dict:
        # 1. Templates must exist before spending any allowance.
        templates_dir = settings.data_dir / "templates"
        if not (templates_dir / LINKEDIN_TEMPLATE).is_file():
            raise HTTPException(500, f"Missing template: templates/{LINKEDIN_TEMPLATE}")
        infographic = load_infographic(templates_dir, settings.max_accessories)
        chosen = infographic.templates.get(body.template)
        if chosen is None:
            raise HTTPException(422, f"Unknown template; choose one of: {', '.join(infographic.templates)}")
        text_model, image_model = gemini()
        load_post = post_loader_or_fail()

        # 2. Reserve two units: the draft and the infographic.
        await reserve(app.state.redis, settings, client_ip(request), 2)

        # 3. Generate.
        out_dir = settings.data_dir / "output" / "post-me" / uuid.uuid4().hex[:12]
        result = await run_post_me(
            text_model, image_model, body.post_id, load_post, templates_dir, infographic, body.template, out_dir, settings
        )
        files = {
            "draft_file": str((out_dir / "linkedin.md").relative_to(settings.data_dir)),
            "infographic_file": str(result.infographic.relative_to(settings.data_dir)),
        }
        visuals = {"template": result.template, "accessories": result.accessories}
        save_meta(out_dir, {"post_id": body.post_id, **visuals, **files})
        return {"draft": result.draft, **files, **visuals}

    @app.get("/post-me/assets")
    def list_post_assets() -> dict:
        """What the infographic can use, images inline: a client can show the
        templates and pick one for `template` without another request."""
        infographic = load_infographic(settings.data_dir / "templates", settings.max_accessories)
        return {
            "instructions": infographic.instructions,
            "templates": [
                {
                    "name": t.name, "summary": t.summary, "requires": list(t.requires),
                    "instructions": t.description, "image": t.data_url(),
                }
                for t in infographic.templates.values()
            ],
            "accessories": [
                {"name": v.name, "description": v.description, "image": v.data_url()}
                for v in infographic.accessories.values()
            ],
        }

    @app.get("/post-me")
    def list_post_runs(limit: Annotated[int, Query(ge=1, le=200)] = 50) -> dict:
        return {"runs": list_runs(settings.data_dir / "output" / "post-me", limit)}

    return app


def __getattr__(name: str):
    """Lets `uvicorn nopitools.api:app` work. The app is built on first access
    (reading `.env` then), so importing this module never needs settings."""
    if name == "app":
        global app
        app = create_app()
        return app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
