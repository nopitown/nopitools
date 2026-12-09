"""Post me routes: generate a draft and infographic, list what the infographic
can use, list past runs."""

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, StringConstraints

from ..core.quota import reserve
from ..core.runs import list_runs, save_meta
from ..post_me.run import LINKEDIN_TEMPLATE, load_infographic, run_post_me
from .deps import gemini, post_loader, settings_of
from .security import client_ip

router = APIRouter(prefix="/post-me")


class PostMeRequest(BaseModel):
    # Unknown fields are refused, so a removed or misspelled option fails loudly
    # instead of being ignored.
    model_config = ConfigDict(extra="forbid")

    post_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    # The infographic template, by name (see GET /post-me/assets). It brings
    # its own instructions and the accessories it requires.
    template: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


@router.post("")
async def post_me(request: Request, body: PostMeRequest) -> dict:
    settings = settings_of(request)
    # 1. Templates must exist before spending any allowance.
    templates_dir = settings.data_dir / "templates"
    if not (templates_dir / LINKEDIN_TEMPLATE).is_file():
        raise HTTPException(500, f"Missing template: templates/{LINKEDIN_TEMPLATE}")
    infographic = load_infographic(templates_dir, settings.max_accessories)
    chosen = infographic.templates.get(body.template)
    if chosen is None:
        raise HTTPException(422, f"Unknown template; choose one of: {', '.join(infographic.templates)}")
    text_model, image_model = gemini(request)
    load_post = post_loader(request)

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
    settings = settings_of(request)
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
    return {"runs": list_runs(settings_of(request).data_dir / "output" / "post-me", limit)}
