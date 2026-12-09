"""Client secret check and caller IP."""

import json
import secrets

from fastapi import Request

from ..config import Settings


class ClientSecretMiddleware:
    """Refuses any request without the right X-Client-Secret header.

    It runs as raw ASGI middleware, before FastAPI reads the request body, so an
    unknown caller can't make the server receive an upload or parse JSON."""

    def __init__(self, app, secret: str):
        self.app = app
        self.secret = secret.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        sent = next((v for k, v in scope["headers"] if k == b"x-client-secret"), b"")
        if secrets.compare_digest(sent, self.secret):
            return await self.app(scope, receive, send)
        body = json.dumps({"detail": "Forbidden"}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
            }
        )
        await send({"type": "http.response.body", "body": body})


def client_ip(request: Request) -> str:
    """The connecting address. X-Forwarded-For is only believed when the
    connection comes from a configured trusted proxy, because anyone can
    send that header."""
    settings: Settings = request.app.state.settings
    peer = request.client.host if request.client else "unknown"
    trusted = settings.trusted_proxy_set
    if peer not in trusted:
        return peer
    hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    # Walk from the right: the first address that isn't one of our proxies
    # is the real client. Entries further left could be forged.
    for hop in reversed(hops):
        if hop not in trusted:
            return hop
    return peer
