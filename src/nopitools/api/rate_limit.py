"""The daily limits, from the HTTP side: who is calling, and reserving units
for them. The counting itself (Redis) is in core/quota.py."""

from fastapi import Request

from ..config import Settings
from ..core.quota import reserve


async def reserve_for_caller(request: Request, units: int) -> None:
    """Reserves `units` outputs for the caller today, or raises QuotaExceeded /
    QuotaUnavailable. Routes call it only after every free check has passed."""
    state = request.app.state
    await reserve(state.redis, state.settings, caller_ip(request), units)


def caller_ip(request: Request) -> str:
    """The caller's real IP. X-Forwarded-For is only believed when the
    connection comes from a configured trusted proxy, because anyone can
    send that header."""
    settings: Settings = request.app.state.settings
    connected_ip = request.client.host if request.client else "unknown"
    trusted_proxies = settings.trusted_proxy_set
    if connected_ip not in trusted_proxies:
        return connected_ip
    forwarded_ips = [ip.strip() for ip in request.headers.get("x-forwarded-for", "").split(",") if ip.strip()]
    # Walk from the right: the first address that isn't one of our proxies
    # is the real caller. Entries further left could be forged.
    for ip in reversed(forwarded_ips):
        if ip not in trusted_proxies:
            return ip
    return connected_ip
