"""Icon me routes: generate icons, list past runs."""

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict

from ..config import Settings
from ..core.quota import reserve
from ..core.runs import list_runs, save_meta
from ..icon_me.run import load_icon_references, run_icon_me
from .client import client_ip
from .gemini import gemini

router = APIRouter(prefix="/icon-me")


class IconMeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variations: list[str]


@router.post("")
async def icon_me(request: Request, body: IconMeRequest) -> dict:
    settings: Settings = request.app.state.settings
    # 1. Validate everything before spending any allowance.
    variations = [v.strip() for v in body.variations]
    if not variations or any(not v for v in variations):
        raise HTTPException(422, "Every variation needs a description")
    if len(variations) > settings.max_variations:
        raise HTTPException(422, f"At most {settings.max_variations} variations per request")
    if any(len(v) > settings.max_variation_chars for v in variations):
        raise HTTPException(422, f"Each variation can have at most {settings.max_variation_chars} characters")
    references = load_icon_references(settings.data_dir / "templates")
    text_model, image_model = gemini(request)

    # 2. Reserve one unit per icon.
    await reserve(request.app.state.redis, settings, client_ip(request), len(variations))

    # 3. Generate.
    out_dir = settings.data_dir / "output" / "icon-me" / uuid.uuid4().hex[:12]
    paths = await run_icon_me(text_model, image_model, references, variations, out_dir, settings)
    files = [str(p.relative_to(settings.data_dir)) for p in paths]
    save_meta(out_dir, {"variations": variations, "files": files})
    return {"files": files}


@router.get("")
def list_icon_runs(request: Request, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> dict:
    return {"runs": list_runs(request.app.state.settings.data_dir / "output" / "icon-me", limit)}
