from starlette.requests import Request

from nopitools.api.rate_limit import caller_ip
from nopitools.config import Settings


def fake_request(connected_ip: str, xff: str | None, trusted: str) -> Request:
    headers = [(b"x-forwarded-for", xff.encode())] if xff else []
    settings = Settings(
        _env_file=None, client_secret="s" * 32, trusted_proxies=trusted,
        gemini_api_key="k", text_model="t", image_model="i",
    )

    class State:
        pass

    app = type("App", (), {"state": State()})()
    app.state.settings = settings
    return Request({"type": "http", "client": (connected_ip, 1234), "headers": headers, "app": app})


def test_forwarded_header_ignored_from_untrusted_caller():
    assert caller_ip(fake_request("9.9.9.9", xff="1.1.1.1", trusted="")) == "9.9.9.9"


def test_forwarded_header_used_from_trusted_proxy():
    assert caller_ip(fake_request("10.0.0.1", xff="6.6.6.6, 1.1.1.1", trusted="10.0.0.1")) == "1.1.1.1"
