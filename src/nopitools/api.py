"""HTTP routes."""

import io
import uuid
from typing import Annotated

import redis.asyncio as aioredis
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from PIL import Image

from . import models
from .config import Settings
from .icon_me import run_icon_me
from .images import GenerationFailed
from .quota import QuotaExceeded, QuotaUnavailable, reserve
from .security import client_ip, require_client

ALLOWED_IMAGES = {"PNG": ("image/png", ".png"), "JPEG": ("image/jpeg", ".jpg"), "WEBP": ("image/webp", ".webp")}


def create_app(settings: Settings | None = None, redis=None, text_model=None, image_model=None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(
        title="Nopitools",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(require_client)],
    )
    app.state.settings = settings
    app.state.redis = redis or aioredis.from_url(settings.redis_url)
    # Real Gemini models are built on first use, so the app starts without a key.
    app.state.text_model = text_model
    app.state.image_model = image_model

    def text():
        if app.state.text_model is None:
            app.state.text_model = models.text_model(settings)
        return app.state.text_model

    def image():
        if app.state.image_model is None:
            app.state.image_model = models.image_model(settings)
        return app.state.image_model

    @app.exception_handler(QuotaExceeded)
    async def quota_exceeded(_: Request, e: QuotaExceeded):
        return JSONResponse({"detail": str(e)}, status_code=429)

    @app.exception_handler(QuotaUnavailable)
    async def quota_unavailable(_: Request, e: QuotaUnavailable):
        return JSONResponse({"detail": str(e)}, status_code=503)

    @app.exception_handler(GenerationFailed)
    async def generation_failed(_: Request, e: GenerationFailed):
        return JSONResponse({"detail": str(e)}, status_code=502)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/icon-me")
    async def icon_me(
        request: Request,
        illustration: Annotated[UploadFile, File()],
        variations: Annotated[list[str], Form()],
    ) -> dict:
        # 1. Validate everything before spending any allowance.
        variations = [v.strip() for v in variations]
        if not variations or any(not v for v in variations):
            raise HTTPException(422, "Every variation needs a description")
        if len(variations) > settings.max_variations:
            raise HTTPException(422, f"At most {settings.max_variations} variations per request")

        limit = settings.max_upload_mb * 1024 * 1024
        data = await illustration.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(413, f"Illustration is larger than {settings.max_upload_mb} MB")
        mime, ext = _check_image(data)

        # 2. Reserve one unit per icon.
        await reserve(app.state.redis, settings, client_ip(request), len(variations))

        # 3. Generate. Files are named by run id, never by the uploaded name.
        run_id = uuid.uuid4().hex[:12]
        input_dir = settings.data_dir / "input"
        input_dir.mkdir(parents=True, exist_ok=True)
        (input_dir / f"{run_id}{ext}").write_bytes(data)
        out_dir = settings.data_dir / "output" / "icon-me" / run_id
        paths = await run_icon_me(text(), image(), data, mime, variations, out_dir, settings)
        return {"files": [str(p.relative_to(settings.data_dir)) for p in paths]}

    return app


def _check_image(data: bytes) -> tuple[str, str]:
    """Returns (mime type, file extension), or raises 422 if it isn't a PNG, JPEG or WEBP."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format
            img.verify()
    except Exception:
        raise HTTPException(422, "Illustration must be a PNG, JPEG or WEBP image") from None
    if fmt not in ALLOWED_IMAGES:
        raise HTTPException(422, "Illustration must be a PNG, JPEG or WEBP image")
    return ALLOWED_IMAGES[fmt]
