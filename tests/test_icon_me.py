import asyncio
import itertools

import fakeredis
import pytest
from fastapi.testclient import TestClient
from langchain_core.tools import tool
from PIL import Image

from nopitools.core.agent import run_agent
from nopitools.api import create_app
from nopitools.core.images import GenerationFailed
from nopitools.core.quota import ip_key

from .fakes import FakeGemini, FakeImageModel, FakeToolModel, call, done, png_bytes


@pytest.fixture
def redis():
    return fakeredis.FakeAsyncRedis()


@pytest.fixture
def references(settings):
    d = settings.data_dir / "templates" / "icon-references"
    d.mkdir(parents=True)
    (d / "wink.png").write_bytes(png_bytes("red"))
    (d / "question.png").write_bytes(png_bytes("green"))
    return d


def make_client(settings, redis, responses, image_model=None):
    image_model = FakeGemini.use(FakeToolModel(responses), image_model)
    app = create_app(settings, redis=redis)
    return TestClient(app, headers={"X-Client-Secret": settings.client_secret}), image_model


def post(client, variations):
    return client.post("/icon-me", json={"variations": variations})


def used(redis) -> int | None:
    v = asyncio.run(redis.get(ip_key("testclient")))
    return int(v) if v is not None else None


def sent_images(image_model, call_index=0) -> list[str]:
    return [b["image_url"]["url"] for b in image_model.prompts[call_index][0].content if b.get("type") == "image_url"]


@pytest.mark.parametrize("custom_output", [False, True])
def test_creates_one_file_per_variation(settings, redis, references, custom_output):
    if custom_output:
        settings.output_dir = settings.data_dir.parent / f"{settings.data_dir.name}-custom-output"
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
    for file in files:
        with Image.open(settings.data_dir / file) as icon:
            assert icon.format == "PNG"
            assert icon.mode == "RGBA"
            assert icon.getchannel("A").getextrema() == (0, 255)
    assert used(redis) == 2
    assert image_model.calls == 2
    assert client.get("/icon-me").json()["runs"][0]["files"] == files


def test_every_reference_is_sent(settings, redis, references):
    client, image_model = make_client(settings, redis, [call("generate_icon", variation_index=0, prompt="p"), done()])
    assert post(client, ["waving"]).status_code == 200
    assert len(sent_images(image_model)) == 2


def test_missing_references_use_no_units(settings, redis):
    client, _ = make_client(settings, redis, [])
    r = post(client, ["waving"])
    assert r.status_code == 500
    assert "icon-references" in r.json()["detail"]
    assert used(redis) is None


def test_broken_reference_uses_no_units(settings, redis, references):
    (references / "broken.png").write_bytes(b"not an image")
    client, _ = make_client(settings, redis, [])
    assert post(client, ["waving"]).status_code == 500
    assert used(redis) is None


@pytest.mark.parametrize("variations", [[], ["  "], ["v"] * 10])
def test_rejects_bad_variations(settings, redis, references, variations):
    client, _ = make_client(settings, redis, [])
    assert post(client, variations).status_code == 422
    assert used(redis) is None


def test_rejects_too_long_variation(settings, redis, references):
    client, _ = make_client(settings, redis, [])
    assert post(client, ["x" * (settings.max_variation_chars + 1)]).status_code == 422
    assert used(redis) is None


@pytest.mark.parametrize("reply", ["text", "opaque"])
def test_reply_without_transparent_icon_is_502(settings, redis, references, reply):
    client, _ = make_client(
        settings, redis, [call("generate_icon", variation_index=0, prompt="p"), done()], FakeImageModel(returns=reply)
    )
    assert post(client, ["waving"]).status_code == 502
    assert not any((settings.data_dir / "output").rglob("*.png"))


def test_image_model_failure_is_logged(settings, redis, references, caplog):
    client, _ = make_client(
        settings, redis, [call("generate_icon", variation_index=0, prompt="p"), done()], FakeImageModel(returns="text")
    )
    with caplog.at_level("WARNING", logger="nopitools"):
        assert post(client, ["waving"]).status_code == 502
    assert "without an image" in caplog.text


def test_agent_cannot_exceed_reservation(settings, redis, references):
    script = [
        call("generate_icon", "1", variation_index=0, prompt="p"),
        call("generate_icon", "2", variation_index=0, prompt="again"),
        call("generate_icon", "3", variation_index=5, prompt="extra"),
        done(),
    ]
    client, image_model = make_client(settings, redis, script)
    assert post(client, ["waving"]).status_code == 200
    assert image_model.calls == 1


def test_agent_that_generates_nothing_is_502(settings, redis, references):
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
