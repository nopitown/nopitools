"""Refuses requests without the client secret, before anything else runs."""

import json
import secrets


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
