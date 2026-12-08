import asyncio
import itertools
from pathlib import Path

import fakeredis
import pytest
from fastapi.testclient import TestClient
from langchain_core.tools import tool

from nopitools.agent import run_agent
from nopitools.api import create_app
from nopitools.images import GenerationFailed
from nopitools.quota import ip_key

from .fakes import FakeImageModel, FakeToolModel, call, done, png_bytes


@pytest.fixture
def redis():
    return fakeredis.FakeAsyncRedis()


def make_client(settings, redis, responses, image_model=None):
    image_model = image_model or FakeImageModel()
    app = create_app(settings, redis=redis, text_model=FakeToolModel(responses), image_model=image_model)
    return TestClient(app, headers={"X-Client-Secret": settings.client_secret}), image_model


def post(client, variations, data=None, name="me.png"):
    return client.post(
        "/icon-me",
        files={"illustration": (name, data if data is not None else png_bytes(), "image/png")},
        data={"variations": variations},
    )


def used(redis) -> int | None:
    v = asyncio.run(redis.get(ip_key("testclient")))
    return int(v) if v is not None else None


def test_creates_one_file_per_variation(settings, redis):
    script = [
        call("generate_icon", "1", variation_index=0, prompt="waving"),
        call("generate_icon", "2", variation_index=1, prompt="with a laptop"),
        done(),
    ]
    client, image_model = make_client(settings, redis, script)
    r = post(client, ["waving", "with a laptop"])
    assert r.status_code == 200, r.text
    files = r.json()["files"]
    assert len(files) == 2
    assert all((settings.data_dir / f).is_file() for f in files)
    assert used(redis) == 2
    # the reference image is sent along with each prompt
    assert image_model.calls == 2


def test_reference_saved_under_input_not_uploaded_name(settings, redis):
    client, _ = make_client(settings, redis, [call("generate_icon", variation_index=0, prompt="p"), done()])
    assert post(client, ["waving"], name="../../evil.png").status_code == 200
    saved = list((settings.data_dir / "input").iterdir())
    assert len(saved) == 1 and saved[0].name != "evil.png" and saved[0].suffix == ".png"


def test_rejects_non_image(settings, redis):
    client, _ = make_client(settings, redis, [])
    assert post(client, ["waving"], data=b"hello, not an image").status_code == 422
    assert used(redis) is None


def test_rejects_large_upload(settings, redis):
    settings.max_upload_mb = 1
    client, _ = make_client(settings, redis, [])
    assert post(client, ["waving"], data=b"x" * (1024 * 1024 + 1)).status_code == 413
    assert used(redis) is None


@pytest.mark.parametrize("variations", [[], ["  "], ["v"] * 10])
def test_rejects_bad_variations(settings, redis, variations):
    client, _ = make_client(settings, redis, [])
    assert post(client, variations).status_code == 422
    assert used(redis) is None


def test_text_only_reply_is_502(settings, redis):
    client, _ = make_client(
        settings, redis, [call("generate_icon", variation_index=0, prompt="p"), done()], FakeImageModel(returns="text")
    )
    assert post(client, ["waving"]).status_code == 502
    assert not (settings.data_dir / "output").exists() or not any((settings.data_dir / "output").rglob("*.png"))


def test_agent_cannot_exceed_reservation(settings, redis):
    script = [
        call("generate_icon", "1", variation_index=0, prompt="p"),
        call("generate_icon", "2", variation_index=0, prompt="again"),
        call("generate_icon", "3", variation_index=5, prompt="extra"),
        done(),
    ]
    client, image_model = make_client(settings, redis, script)
    assert post(client, ["waving"]).status_code == 200
    assert image_model.calls == 1


def test_agent_that_generates_nothing_is_502(settings, redis):
    client, image_model = make_client(settings, redis, [done("I'd rather not.")])
    assert post(client, ["waving"]).status_code == 502
    assert image_model.calls == 0


def test_agent_stops_at_call_limit(settings):
    @tool
    def ping() -> str:
        """Ping."""
        return "pong"

    forever = (call("ping", str(i)) for i in itertools.count())
    with pytest.raises(GenerationFailed):
        asyncio.run(run_agent(FakeToolModel(forever), [ping], "system", "task", settings))


def test_missing_gemini_config_uses_no_units(settings, redis):
    settings.gemini_api_key = ""
    app = create_app(settings, redis=redis)  # real models, built on first use
    client = TestClient(app, headers={"X-Client-Secret": settings.client_secret})
    r = post(client, ["waving"])
    assert r.status_code == 500
    assert "Gemini" in r.json()["detail"]
    assert used(redis) is None


def test_rejects_too_long_variation(settings, redis):
    client, _ = make_client(settings, redis, [])
    assert post(client, ["x" * (settings.max_variation_chars + 1)]).status_code == 422
    assert used(redis) is None


def test_image_model_failure_is_logged(settings, redis, caplog):
    client, _ = make_client(
        settings, redis, [call("generate_icon", variation_index=0, prompt="p"), done()], FakeImageModel(returns="text")
    )
    with caplog.at_level("WARNING", logger="nopitools"):
        assert post(client, ["waving"]).status_code == 502
    assert "without an image" in caplog.text
