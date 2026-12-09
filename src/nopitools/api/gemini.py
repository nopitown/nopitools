"""The Gemini models the routes use.

Real models are built on first use, so the app starts without a key. Routes
call this after validating the request and before reserving units, so a missing
key never costs units."""

from fastapi import HTTPException, Request

from ..config import Settings
from ..core import models


def gemini(request: Request):
    """The text and image models: the ones given to create_app, or Gemini's."""
    state = request.app.state
    settings: Settings = state.settings
    try:
        if state.text_model is None:
            state.text_model = models.text_model(settings)
        if state.image_model is None:
            state.image_model = models.image_model(settings)
    except Exception:
        raise HTTPException(500, "Gemini is not configured: check GEMINI_API_KEY, TEXT_MODEL and IMAGE_MODEL") from None
    return state.text_model, state.image_model
