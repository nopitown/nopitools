import asyncio
import base64
import json

import fakeredis
import pytest
from fastapi.testclient import TestClient
from langchain_core.tools import StructuredTool, ToolException

from nopitools.api import create_app
from nopitools.directus import PostNotFound, fetch_post
from nopitools.quota import ip_key
from nopitools.visuals import write_label

from .fakes import FakeImageModel, FakeToolModel, call, done, png_bytes

POST = json.dumps({"id": "42", "title": "Made-up post", "content": "Three tips for tiny icons."})

# Distinct images so tests can tell which ones were sent.
IMAGES = {
    "references/plain": png_bytes("white"),
    "references/with-mascot": png_bytes("gray"),
    "accessories/wink": png_bytes("red"),
    "accessories/logo": png_bytes("black"),
    "accessories/mascot": png_bytes("pink"),
    "accessories/sticker": png_bytes("yellow"),
}
ON_REQUEST = {"accessories/mascot"}


@pytest.fixture
def redis():
    return fakeredis.FakeAsyncRedis()


@pytest.fixture
def templates(settings):
    d = settings.data_dir / "templates"
    (d / "infographic").mkdir(parents=True)
    (d / "linkedin.md").write_text("Hook\n\n3 bullets\n\nLink")
    (d / "infographic" / "template.md").write_text("Two columns {left, right}, brand colours teal and orange.")
    for key, data in IMAGES.items():
        path = d / "infographic" / f"{key}.png"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        write_label(path.with_suffix(".md"), f"Label of {key.split('/')[1]}.", only_on_request=key in ON_REQUEST)
    return d


async def found(post_id: str) -> str:
    return POST


async def missing(post_id: str) -> str:
    raise PostNotFound(post_id)


def choose(call_id="4", reference="plain", accessories=("wink",)):
    return call("choose_visuals", call_id, reference=reference, accessories=list(accessories))


def generate(call_id="5", prompt="Infographic: three tips"):
    return call("generate_infographic", call_id, prompt=prompt)


START = [
    call("read_post", "1"),
    call("read_linkedin_template", "2"),
    call("save_draft", "3", text="Tiny icons, big impact."),
]
HAPPY = START + [choose(), generate(), done()]


def make_client(settings, redis, responses, load_post=found, image_model=None):
    image_model = image_model or FakeImageModel()
    app = create_app(
        settings, redis=redis, text_model=FakeToolModel(responses), image_model=image_model, post_loader=load_post
    )
    return TestClient(app, headers={"X-Client-Secret": settings.client_secret}), image_model


def used(redis):
    v = asyncio.run(redis.get(ip_key("testclient")))
    return int(v) if v is not None else None


def sent(image_model, call_index=0):
    content = image_model.prompts[call_index][0].content
    texts = " ".join(b["text"] for b in content if b.get("type") == "text")
    images = [b["image_url"]["url"] for b in content if b.get("type") == "image_url"]
    return texts, images


def url(key: str) -> str:
    return "data:image/png;base64," + base64.b64encode(IMAGES[key]).decode()


# --- the whole run ---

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


def test_choice_is_saved_in_meta(settings, redis, templates):
    client, _ = make_client(settings, redis, START + [choose(accessories=["wink", "logo"]), generate(), done()])
    body = client.post("/post-me", json={"post_id": "42"}).json()
    meta = json.loads((settings.data_dir / body["infographic_file"]).with_name("meta.json").read_text())
    assert meta["reference"] == "plain"
    assert meta["accessories"] == ["wink", "logo"]


def test_missing_post_is_404(settings, redis, templates):
    client, image_model = make_client(settings, redis, HAPPY, load_post=missing)
    assert client.post("/post-me", json={"post_id": "nope"}).status_code == 404
    assert image_model.calls == 0


def test_missing_draft_is_502(settings, redis, templates):
    client, _ = make_client(settings, redis, [call("read_post", "1"), choose(), generate(), done()])
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 502


@pytest.mark.parametrize("post_id", ["", "   ", "x" * 101])
def test_bad_post_id_is_422(settings, redis, templates, post_id):
    client, _ = make_client(settings, redis, HAPPY)
    assert client.post("/post-me", json={"post_id": post_id}).status_code == 422
    assert used(redis) is None


# --- only the chosen images are sent ---

def test_sends_only_the_chosen_reference_and_accessories(settings, redis, templates):
    client, image_model = make_client(settings, redis, START + [choose(accessories=["logo"]), generate(), done()])
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 200
    texts, images = sent(image_model)
    assert images == [url("references/plain"), url("accessories/logo")]
    assert "Label of logo." in texts  # each image travels with its label
    assert "teal and orange" in texts and "three tips" in texts


def test_no_accessories_is_fine(settings, redis, templates):
    client, image_model = make_client(settings, redis, START + [choose(accessories=[]), generate(), done()])
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 200
    assert sent(image_model)[1] == [url("references/plain")]


def test_catalog_with_labels_is_in_the_agents_instructions(settings, templates):
    from nopitools.post_me import load_infographic_template, visuals_catalog

    catalog = visuals_catalog(load_infographic_template(templates), use=[])
    assert "wink: Label of wink." in catalog
    assert "mascot" in catalog and "only when requested" in catalog


# --- the selection step's rules ---

def test_generate_before_choosing_is_refused(settings, redis, templates):
    client, image_model = make_client(settings, redis, START + [generate("4"), done()])
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 502
    assert image_model.calls == 0


@pytest.mark.parametrize(
    "bad_choice",
    [
        {"reference": "nope", "accessories": ["wink"]},
        {"reference": "plain", "accessories": ["nope"]},
        {"reference": "plain", "accessories": ["wink", "logo", "sticker", "wink"]},  # duplicate
        {"reference": "plain", "accessories": ["wink", "logo", "sticker", "mascot"]},  # over the max of 3
        {"reference": "plain", "accessories": ["mascot"]},  # only on request
    ],
)
def test_bad_choice_is_refused_and_can_be_corrected(settings, redis, templates, bad_choice):
    script = START + [call("choose_visuals", "4", **bad_choice), choose("5"), generate("6"), done()]
    client, image_model = make_client(settings, redis, script)
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 200
    assert sent(image_model)[1] == [url("references/plain"), url("accessories/wink")]


def test_requested_accessory_is_allowed_and_always_included(settings, redis, templates):
    client, image_model = make_client(settings, redis, START + [choose(accessories=["wink"]), generate(), done()])
    r = client.post("/post-me", json={"post_id": "42", "use": ["mascot"]})
    assert r.status_code == 200
    assert url("accessories/mascot") in sent(image_model)[1]


def test_requested_accessories_count_towards_the_max(settings, redis, templates):
    script = START + [choose(accessories=["wink", "logo", "sticker"]), choose("5", accessories=["wink", "logo"]),
                      generate("6"), done()]
    client, image_model = make_client(settings, redis, script)
    assert client.post("/post-me", json={"post_id": "42", "use": ["mascot"]}).status_code == 200
    assert len(sent(image_model)[1]) == 4  # reference + mascot + 2 chosen


@pytest.mark.parametrize("use", [["nope"], ["wink", "logo", "sticker", "mascot"]])
def test_bad_use_is_422_and_uses_no_units(settings, redis, templates, use):
    client, _ = make_client(settings, redis, HAPPY)
    assert client.post("/post-me", json={"post_id": "42", "use": use}).status_code == 422
    assert used(redis) is None


def test_infographic_before_reading_post_is_refused(settings, redis, templates):
    script = [choose("1"), generate("2"), call("save_draft", "3", text="x"), done()]
    client, image_model = make_client(settings, redis, script)
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 502
    assert image_model.calls == 0


def test_infographic_generated_once(settings, redis, templates):
    client, image_model = make_client(settings, redis, START + [choose(), generate(), generate("6"), done()])
    assert client.post("/post-me", json={"post_id": "42"}).status_code == 200
    assert image_model.calls == 1


# --- setup problems never cost units ---

@pytest.mark.parametrize("path", ["linkedin.md", "infographic/template.md", "infographic/references"])
def test_missing_template_uses_no_units(settings, redis, templates, path):
    import shutil

    target = templates / path
    shutil.rmtree(target) if target.is_dir() else target.unlink()
    client, _ = make_client(settings, redis, HAPPY)
    r = client.post("/post-me", json={"post_id": "42"})
    assert r.status_code == 500
    assert path.split("/")[-1].split(".")[0] in r.json()["detail"]
    assert used(redis) is None


def test_unlabelled_image_uses_no_units(settings, redis, templates):
    (templates / "infographic" / "accessories" / "wink.md").unlink()
    client, _ = make_client(settings, redis, HAPPY)
    r = client.post("/post-me", json={"post_id": "42"})
    assert r.status_code == 500 and "wink" in r.json()["detail"]
    assert used(redis) is None


def test_missing_directus_config_uses_no_units(settings, redis, templates):
    app = create_app(settings, redis=redis, text_model=FakeToolModel(HAPPY), image_model=FakeImageModel())
    client = TestClient(app, headers={"X-Client-Secret": settings.client_secret})
    r = client.post("/post-me", json={"post_id": "42"})
    assert r.status_code == 500
    assert "DIRECTUS_MCP_URL" in r.json()["detail"]
    assert used(redis) is None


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


def test_directus_error_is_logged(caplog):
    tool, _ = items_tool(error=True)
    with caplog.at_level("WARNING", logger="nopitools"), pytest.raises(PostNotFound):
        asyncio.run(fetch_post([tool], "posts", "42"))
    assert "FORBIDDEN" in caplog.text
