"""The HTTP API: routes, client secret, daily quota and the list of past runs."""

from .server import create_app

__all__ = ["create_app"]


def __getattr__(name: str):
    """Lets `uvicorn nopitools.api:app` work. The app is built on first access
    (reading `.env` then), so importing this package never needs settings."""
    if name == "app":
        global app
        app = create_app()
        return app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
