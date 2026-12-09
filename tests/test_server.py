import pytest
from pydantic import ValidationError

from nopitools.config import Settings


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


GEMINI = {"gemini_api_key": "k", "text_model": "t", "image_model": "i"}


def test_app_refuses_to_start_without_secret():
    with pytest.raises(ValidationError, match="client_secret"):
        Settings(_env_file=None, client_secret="", **GEMINI)


@pytest.mark.parametrize("missing", list(GEMINI))
def test_app_refuses_to_start_without_gemini(missing):
    with pytest.raises(ValidationError, match=missing):
        Settings(_env_file=None, client_secret="s" * 32, **{**GEMINI, missing: ""})


def test_secret_checked_before_body_is_read(settings):
    import fakeredis
    from fastapi.testclient import TestClient
    from nopitools.api import create_app

    c = TestClient(create_app(settings, redis=fakeredis.FakeAsyncRedis()))
    assert c.post("/post-me", content=b"{not json", headers={"Content-Type": "application/json"}).status_code == 403
    assert c.post("/icon-me", content=b"x" * (2 * 1024 * 1024)).status_code == 403


def test_module_exposes_app_for_uvicorn(monkeypatch, tmp_path):
    import nopitools.api as api
    from fastapi import FastAPI

    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.setenv("CLIENT_SECRET", "s" * 32)
    for name, value in GEMINI.items():
        monkeypatch.setenv(name.upper(), value)
    assert isinstance(api.app, FastAPI)


def test_app_creates_data_folders(settings):
    import fakeredis
    from nopitools.api import create_app

    create_app(settings, redis=fakeredis.FakeAsyncRedis())
    for name in ("templates", "output"):
        assert (settings.data_dir / name).is_dir()
