"""Post me routes: generate a draft and infographic, list what the infographic
can use, list past runs."""

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, StringConstraints

from ..config import Settings
from ..core.quota import reserve
from ..core.runs import list_runs, save_meta
from ..post_me import directus
from ..post_me.run import LINKEDIN_TEMPLATE, load_infographic, run_post_me
from .client import client_ip
from .gemini import gemini

router = APIRouter(prefix="/post-me")


class PostMeRequest(BaseModel):
    # Unknown fields are refused, so a removed or misspelled option fails loudly
    # instead of being ignored.
    model_config = ConfigDict(extra="forbid")

    post_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    # The infographic template, by name (see GET /post-me/assets). It brings
    # its own instructions and the accessories it requires.
    template: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


def _post_loader(request: Request):
    """How to load a post: the one given to create_app, or Directus. Checked
    before reserving units, so a missing Directus URL never costs units."""
    state = request.app.state
    settings: Settings = state.settings
    if state.post_loader is not None:
        return state.post_loader
    if not settings.directus_mcp_url:
        raise HTTPException(500, "Directus is not configured: set DIRECTUS_MCP_URL")
    return lambda post_id: directus.load_post(settings, post_id)


@router.post("")
async def post_me(request: Request, body: PostMeRequest) -> dict:
    settings: Settings = request.app.state.settings
    # 1. Templates must exist before spending any allowance.
    templates_dir = settings.data_dir / "templates"
    if not (templates_dir / LINKEDIN_TEMPLATE).is_file():
        raise HTTPException(500, f"Missing template: templates/{LINKEDIN_TEMPLATE}")
    infographic = load_infographic(templates_dir, settings.max_accessories)
    chosen = infographic.templates.get(body.template)
    if chosen is None:
        raise HTTPException(422, f"Unknown template; choose one of: {', '.join(infographic.templates)}")
    text_model, image_model = gemini(request)
    load_post = _post_loader(request)

    # 2. Reserve two units: the draft and the infographic.
    await reserve(request.app.state.redis, settings, client_ip(request), 2)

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


@router.get("/assets")
def list_post_assets(request: Request) -> dict:
    """What the infographic can use, images inline: a client can show the
    templates and pick one for `template` without another request."""
    settings: Settings = request.app.state.settings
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


@router.get("")
def list_post_runs(request: Request, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> dict:
    return {"runs": list_runs(request.app.state.settings.data_dir / "output" / "post-me", limit)}
