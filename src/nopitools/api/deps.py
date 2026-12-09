"""What the routes share: settings and the models and loaders built on first use.

Routes call these directly, after validating the request and before reserving
units, so setup problems never cost units."""

from fastapi import HTTPException, Request

from ..config import Settings
from ..core import models
from ..post_me import directus


def settings_of(request: Request) -> Settings:
    return request.app.state.settings


def gemini(request: Request):
    """The text and image models. Real Gemini models are built on first use, so
    the app starts without a key."""
    state, settings = request.app.state, settings_of(request)
    try:
        if state.text_model is None:
            state.text_model = models.text_model(settings)
        if state.image_model is None:
            state.image_model = models.image_model(settings)
    except Exception:
        raise HTTPException(500, "Gemini is not configured: check GEMINI_API_KEY, TEXT_MODEL and IMAGE_MODEL") from None
    return state.text_model, state.image_model


def post_loader(request: Request):
    """How to load a post: the one given to create_app, or Directus."""
    state, settings = request.app.state, settings_of(request)
    if state.post_loader is not None:
        return state.post_loader
    if not settings.directus_mcp_url:
        raise HTTPException(500, "Directus is not configured: set DIRECTUS_MCP_URL")
    return lambda post_id: directus.load_post(settings, post_id)
