"""Builds the app: client secret, error responses, and each tool's routes."""

import logging

import redis.asyncio as aioredis
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..config import Settings
from ..core import models
from ..core.images import GenerationFailed, TemplateError
from ..core.quota import QuotaExceeded, QuotaUnavailable
from ..post_me.directus import PostNotFound
from . import icon_me, post_me
from .middleware import ClientSecretMiddleware

# Each error a tool raises, as an HTTP status. TemplateError is a setup problem.
ERROR_STATUS = {
    QuotaExceeded: 429,
    QuotaUnavailable: 503,
    GenerationFailed: 502,
    TemplateError: 500,
}


def _setup_logging() -> None:
    """Print the app's warnings (failed model calls, Directus errors) to the
    terminal, so problems that look alike to the caller can be told apart."""
    log = logging.getLogger("nopitools")
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)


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
    # Settings already refused to load without Gemini's key and model names.
    # Tests pass fake models instead.
    app.state.text_model = text_model or models.text_model(settings)
    app.state.image_model = image_model or models.image_model(settings)
    app.state.post_loader = post_loader

    for error, status in ERROR_STATUS.items():
        app.add_exception_handler(error, _respond_with(status))

    @app.exception_handler(PostNotFound)
    async def post_not_found(_: Request, e: PostNotFound):
        return JSONResponse({"detail": "Post not found"}, status_code=404)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    app.include_router(icon_me.router)
    app.include_router(post_me.router)
    return app


def _respond_with(status: int):
    async def handler(_: Request, e: Exception):
        return JSONResponse({"detail": str(e)}, status_code=status)
    return handler
