"""HTTP routes."""

import redis.asyncio as aioredis
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from .config import Settings
from .quota import QuotaExceeded, QuotaUnavailable
from .security import require_client


def create_app(settings: Settings | None = None, redis=None) -> FastAPI:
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

    @app.exception_handler(QuotaExceeded)
    async def quota_exceeded(_: Request, e: QuotaExceeded):
        return JSONResponse({"detail": str(e)}, status_code=429)

    @app.exception_handler(QuotaUnavailable)
    async def quota_unavailable(_: Request, e: QuotaUnavailable):
        return JSONResponse({"detail": str(e)}, status_code=503)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    return app
