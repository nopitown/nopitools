"""Who is calling: the caller's IP, used for the per-IP daily limit."""

from fastapi import Request

from ..config import Settings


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
