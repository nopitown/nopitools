"""HTTP routes."""

from fastapi import Depends, FastAPI

from .config import Settings
from .security import require_client


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(
        title="Nopitools",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(require_client)],
    )
    app.state.settings = settings

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    return app
