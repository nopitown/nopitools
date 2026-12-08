import asyncio
import json

import fakeredis
import pytest
from fastapi.testclient import TestClient
from langchain_core.tools import StructuredTool, ToolException

from nopitools.api import create_app
from nopitools.directus import PostNotFound, fetch_post
from nopitools.quota import ip_key

from .fakes import FakeImageModel, FakeToolModel, call, done, png_bytes

POST = json.dumps({"id": "42", "title": "Made-up post", "content": "Three tips for tiny icons."})


@pytest.fixture
def redis():
    return fakeredis.FakeAsyncRedis()


@pytest.fixture
def templates(settings):
    d = settings.data_dir / "templates"
    (d / "infographic" / "faces").mkdir(parents=True)
    (d / "linkedin.md").write_text("Hook\n\n3 bullets\n\nLink")
    (d / "infographic" / "template.md").write_text("Two columns {left, right}, brand colours teal and orange.")
    (d / "infographic" / "reference.png").write_bytes(png_bytes("white"))
    (d / "infographic" / "illustration.png").write_bytes(png_bytes("pink"))
    (d / "infographic" / "faces" / "wink.png").write_bytes(png_bytes("red"))
    (d / "infographic" / "faces" / "angry.png").write_bytes(png_bytes("black"))
    return d


async def found(post_id: str) -> str:
    return POST


async def missing(post_id: str) -> str:
    raise PostNotFound(post_id)


HAPPY = [
    call("read_post", "1"),
    call("read_linkedin_template", "2"),
    call("save_draft", "3", text="Tiny icons, big impact."),
    call("generate_infographic", "4", prompt="Infographic: three tips", face="wink"),
    done(),
]


def make_client(settings, redis, responses, load_post=found, image_model=None):
    image_model = image_model or FakeImageModel()
    app = create_app(
        settings, redis=redis, text_model=FakeToolModel(responses), image_model=image_model, post_loader=load_post
    )
    return TestClient(app, headers={"X-Client-Secret": settings.client_secret}), image_model


def used(redis):
    v = asyncio.run(redis.get(ip_key("testclient")))
    return int(v) if v is not None else None


def test_returns_draft_and_infographic(settings, redis, templates):
    client, image_model = make_client(settings, redis, HAPPY)
    r = client.post("/post-me", json={"post_id": "42"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["draft"] == "Tiny icons, big impact."
    assert (settings.data_dir / body["draft_file"]).read_text() == "Tiny icons, big impact."
    assert (settings.data_dir / body["infographic_file"]).is_file()
    assert used(redis) == 2
    assert image_model.calls == 1


def test_missing_post_is_404(settings, redis, templates):
    client, image_model = make_client(settings, redis, HAPPY, load_post=missing)
    assert client.post("/post-me", json={"post_id": "nope"}).status_code == 404
    assert image_model.calls == 0


def test_infographic_before_reading_post_is_refused(settings, redis, templates):
    script = [call("generate_infographic", "1", prompt="made up", face="wink"), call("save_draft", "2", text="x"), done()]
    client, image_model = make_client(settings, redis, script)
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 502
    assert image_model.calls == 0


@pytest.mark.parametrize("post_id", ["", "   ", "x" * 101])
def test_bad_post_id_is_422(settings, redis, templates, post_id):
    client, _ = make_client(settings, redis, HAPPY)
    assert client.post("/post-me", json={"post_id": post_id}).status_code == 422
    assert used(redis) is None


def test_infographic_generated_once(settings, redis, templates):
    script = HAPPY[:4] + [call("generate_infographic", "5", prompt="again", face="wink"), done()]
    client, image_model = make_client(settings, redis, script)
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 200
    assert image_model.calls == 1


def test_missing_draft_is_502(settings, redis, templates):
    script = [call("read_post", "1"), call("generate_infographic", "2", prompt="p", face="wink"), done()]
    client, _ = make_client(settings, redis, script)
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 502


# --- fetch_post, against a fake Directus `items` tool ---

def items_tool(result=None, error=False):
    received = {}

    def items(action: str, collection: str, keys: list[str] | None = None, query: dict | None = None) -> str:
        received.update(action=action, collection=collection, keys=keys, query=query)
        if error:
            raise ToolException("FORBIDDEN")
        return result

    return StructuredTool.from_function(items, name="items", description="Directus items"), received


def test_fetch_post_only_reads(settings):
    tool, received = items_tool(POST)
    assert asyncio.run(fetch_post([tool], "posts", "42")) == POST
    assert received == {"action": "read", "collection": "posts", "keys": ["42"], "query": None}


@pytest.mark.parametrize("result", ["[]", "null", ""])
def test_fetch_post_empty_is_not_found(result):
    tool, _ = items_tool(result)
    with pytest.raises(PostNotFound):
        asyncio.run(fetch_post([tool], "posts", "42"))


def test_fetch_post_directus_error_is_not_found():
    tool, _ = items_tool(error=True)
    with pytest.raises(PostNotFound):
        asyncio.run(fetch_post([tool], "posts", "42"))


def test_missing_directus_config_uses_no_units(settings, redis, templates):
    app = create_app(settings, redis=redis, text_model=FakeToolModel(HAPPY), image_model=FakeImageModel())
    client = TestClient(app, headers={"X-Client-Secret": settings.client_secret})
    r = client.post("/post-me", json={"post_id": "42"})
    assert r.status_code == 500
    assert "DIRECTUS_MCP_URL" in r.json()["detail"]
    assert used(redis) is None


def test_directus_error_is_logged(caplog):
    tool, _ = items_tool(error=True)
    with caplog.at_level("WARNING", logger="nopitools"), pytest.raises(PostNotFound):
        asyncio.run(fetch_post([tool], "posts", "42"))
    assert "FORBIDDEN" in caplog.text


def sent(image_model, call_index=0):
    content = image_model.prompts[call_index][0].content
    texts = " ".join(b["text"] for b in content if b.get("type") == "text")
    images = [b["image_url"]["url"] for b in content if b.get("type") == "image_url"]
    return texts, images


def as_data_url(data: bytes, mime="image/png") -> str:
    import base64

    return f"data:{mime};base64," + base64.b64encode(data).decode()


@pytest.mark.parametrize(
    "path", ["linkedin.md", "infographic/template.md", "infographic/reference.png", "infographic/faces"]
)
def test_missing_template_uses_no_units(settings, redis, templates, path):
    import shutil

    target = templates / path
    shutil.rmtree(target) if target.is_dir() else target.unlink()
    client, _ = make_client(settings, redis, HAPPY)
    r = client.post("/post-me", json={"post_id": "42"})
    assert r.status_code == 500
    assert path.split("/")[-1].split(".")[0] in r.json()["detail"]
    assert used(redis) is None


def test_broken_template_image_uses_no_units(settings, redis, templates):
    (templates / "infographic" / "faces" / "wink.png").write_bytes(b"not an image")
    client, _ = make_client(settings, redis, HAPPY)
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 500
    assert used(redis) is None


def test_sends_reference_and_only_the_chosen_face(settings, redis, templates):
    client, image_model = make_client(settings, redis, HAPPY)
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 200
    texts, images = sent(image_model)
    assert images == [
        as_data_url((templates / "infographic" / "reference.png").read_bytes()),
        as_data_url((templates / "infographic" / "faces" / "wink.png").read_bytes()),
    ]
    assert "teal and orange" in texts and "three tips" in texts


def test_illustration_sent_only_when_asked(settings, redis, templates):
    client, image_model = make_client(settings, redis, HAPPY)
    assert client.post("/post-me", json={"post_id": "42", "illustration": True}).status_code == 200
    _, images = sent(image_model)
    assert as_data_url((templates / "infographic" / "illustration.png").read_bytes()) in images


def test_illustration_asked_but_missing_uses_no_units(settings, redis, templates):
    (templates / "infographic" / "illustration.png").unlink()
    client, _ = make_client(settings, redis, HAPPY)
    r = client.post("/post-me", json={"post_id": "42", "illustration": True})
    assert r.status_code == 500
    assert "illustration" in r.json()["detail"]
    assert used(redis) is None


def test_unknown_face_is_refused_without_using_the_attempt(settings, redis, templates):
    script = HAPPY[:3] + [
        call("generate_infographic", "4", prompt="p", face="sleepy"),
        call("generate_infographic", "5", prompt="p", face="angry"),
        done(),
    ]
    client, image_model = make_client(settings, redis, script)
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 200
    assert image_model.calls == 1


def test_jpeg_reference_sent_with_its_real_type(settings, redis, templates):
    import io
    from PIL import Image

    (templates / "infographic" / "reference.png").unlink()
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buf, "JPEG")
    (templates / "infographic" / "reference.jpg").write_bytes(buf.getvalue())
    client, image_model = make_client(settings, redis, HAPPY)
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 200
    _, images = sent(image_model)
    assert images[0].startswith("data:image/jpeg;base64,")


def test_without_illustration_the_model_is_told_to_leave_it_out(settings, redis, templates):
    client, image_model = make_client(settings, redis, HAPPY)
    client.post("/post-me", json={"post_id": "42"})
    texts, _ = sent(image_model)
    assert "Do not include the large illustration" in texts


def test_with_illustration_the_model_is_not_told_to_leave_it_out(settings, redis, templates):
    client, image_model = make_client(settings, redis, HAPPY)
    client.post("/post-me", json={"post_id": "42", "illustration": True})
    texts, _ = sent(image_model)
    assert "Do not include the large illustration" not in texts


def test_with_illustration_uses_the_illustrated_reference(settings, redis, templates):
    illustrated = png_bytes("purple")
    (templates / "infographic" / "reference-illustration.png").write_bytes(illustrated)
    client, image_model = make_client(settings, redis, HAPPY)
    assert client.post("/post-me", json={"post_id": "42", "illustration": True}).status_code == 200
    _, images = sent(image_model)
    assert images[0] == as_data_url(illustrated)


def test_without_illustration_ignores_the_illustrated_reference(settings, redis, templates):
    (templates / "infographic" / "reference-illustration.png").write_bytes(png_bytes("purple"))
    client, image_model = make_client(settings, redis, HAPPY)
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 200
    _, images = sent(image_model)
    assert images[0] == as_data_url((templates / "infographic" / "reference.png").read_bytes())


def test_with_illustration_falls_back_to_the_plain_reference(settings, redis, templates):
    client, image_model = make_client(settings, redis, HAPPY)
    assert client.post("/post-me", json={"post_id": "42", "illustration": True}).status_code == 200
    _, images = sent(image_model)
    assert images[0] == as_data_url((templates / "infographic" / "reference.png").read_bytes())
