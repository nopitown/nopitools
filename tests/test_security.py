import pytest
from pydantic import ValidationError
from starlette.requests import Request

from nopitools.config import Settings
from nopitools.security import client_ip


def fake_request(peer: str, xff: str | None, trusted: str) -> Request:
    headers = [(b"x-forwarded-for", xff.encode())] if xff else []
    settings = Settings(_env_file=None, client_secret="s" * 32, trusted_proxies=trusted)

    class State:
        pass

    app = type("App", (), {"state": State()})()
    app.state.settings = settings
    return Request({"type": "http", "client": (peer, 1234), "headers": headers, "app": app})


def test_missing_secret_is_forbidden(client):
    assert client.get("/health").status_code == 403


def test_wrong_secret_is_forbidden(client):
    assert client.get("/health", headers={"X-Client-Secret": "nope"}).status_code == 403


def test_right_secret_passes(client, settings):
    r = client.get("/health", headers={"X-Client-Secret": settings.client_secret})
    assert r.status_code == 200


def test_docs_are_disabled(client, settings):
    h = {"X-Client-Secret": settings.client_secret}
    assert client.get("/docs", headers=h).status_code == 404
    assert client.get("/openapi.json", headers=h).status_code == 404


def test_app_refuses_to_start_without_secret():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, client_secret="")


def test_forwarded_header_ignored_from_untrusted_caller():
    assert client_ip(fake_request("9.9.9.9", xff="1.1.1.1", trusted="")) == "9.9.9.9"


def test_forwarded_header_used_from_trusted_proxy():
    assert client_ip(fake_request("10.0.0.1", xff="6.6.6.6, 1.1.1.1", trusted="10.0.0.1")) == "1.1.1.1"


def test_secret_checked_before_body_is_read(settings):
    import fakeredis
    from fastapi.testclient import TestClient
    from nopitools.api import create_app

    c = TestClient(create_app(settings, redis=fakeredis.FakeAsyncRedis()))
    assert c.post("/post-me", content=b"{not json", headers={"Content-Type": "application/json"}).status_code == 403
    assert c.post("/icon-me", files={"illustration": ("a.png", b"x" * (2 * 1024 * 1024))}).status_code == 403


def test_module_exposes_app_for_uvicorn(monkeypatch, tmp_path):
    import nopitools.api as api
    from fastapi import FastAPI

    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.setenv("CLIENT_SECRET", "s" * 32)
    assert isinstance(api.app, FastAPI)


def test_app_creates_data_folders(settings):
    import fakeredis
    from nopitools.api import create_app

    create_app(settings, redis=fakeredis.FakeAsyncRedis())
    for name in ("input", "templates", "output"):
        assert (settings.data_dir / name).is_dir()
