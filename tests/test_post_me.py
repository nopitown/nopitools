import asyncio
import base64
import json

import fakeredis
import pytest
from fastapi.testclient import TestClient
from langchain_core.tools import StructuredTool, ToolException

from nopitools.api import create_app
from nopitools.post_me.directus import PostNotFound, fetch_post
from nopitools.core.quota import ip_key
from nopitools.post_me.visuals import write_label

from .fakes import FakeImageModel, FakeToolModel, call, done, png_bytes

POST = json.dumps({"id": "42", "title": "Made-up post", "content": "Three tips for tiny icons."})

# Distinct images so tests can tell which ones were sent.
IMAGES = {
    "templates/plain": png_bytes("white"),
    "templates/with-mascot": png_bytes("gray"),
    "accessories/wink": png_bytes("red"),
    "accessories/logo": png_bytes("black"),
    "accessories/mascot": png_bytes("pink"),
    "accessories/sticker": png_bytes("yellow"),
}
# The with-mascot template needs the mascot accessory.
REQUIRES = {"templates/with-mascot": ["mascot"]}


@pytest.fixture
def redis():
    return fakeredis.FakeAsyncRedis()


@pytest.fixture
def templates(settings):
    d = settings.data_dir / "templates"
    (d / "infographic").mkdir(parents=True)
    (d / "linkedin.md").write_text("Hook\n\n3 bullets\n\nLink")
    (d / "infographic" / "instructions.md").write_text("Brand colours teal and orange {not a placeholder}.")
    for key, data in IMAGES.items():
        kind, name = key.split("/")
        if kind == "templates":
            folder = d / "infographic" / "templates" / name
            folder.mkdir(parents=True)
            (folder / "reference.png").write_bytes(data)
            write_label(folder / "instructions.md", f"Instructions of {name}.", REQUIRES.get(key, []), f"Summary of {name}.")
        else:
            path = d / "infographic" / kind / f"{name}.png"
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
            write_label(path.with_suffix(".md"), f"Label of {name}.")
    return d


async def found(post_id: str) -> str:
    return POST


async def missing(post_id: str) -> str:
    raise PostNotFound(post_id)


def choose(call_id="4", accessories=("wink",)):
    return call("choose_visuals", call_id, accessories=list(accessories))


def generate(call_id="5", prompt="Infographic: three tips"):
    return call("generate_infographic", call_id, prompt=prompt)


START = [
    call("read_post", "1"),
    call("read_linkedin_template", "2"),
    call("save_draft", "3", text="Tiny icons, big impact."),
]
HAPPY = START + [choose(), generate(), done()]
PLAIN = {"post_id": "42", "template": "plain"}
MASCOT = {"post_id": "42", "template": "with-mascot"}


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
    r = client.post("/post-me", json=PLAIN)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["draft"] == "Tiny icons, big impact."
    assert (settings.data_dir / body["draft_file"]).read_text() == "Tiny icons, big impact."
    assert (settings.data_dir / body["infographic_file"]).is_file()
    assert used(redis) == 2
    assert image_model.calls == 1


def test_choice_is_saved_in_meta(settings, redis, templates):
    client, _ = make_client(settings, redis, START + [choose(accessories=["wink", "logo"]), generate(), done()])
    body = client.post("/post-me", json=PLAIN).json()
    meta = json.loads((settings.data_dir / body["infographic_file"]).with_name("meta.json").read_text())
    assert meta["template"] == "plain"
    assert meta["accessories"] == ["wink", "logo"]


def test_missing_post_is_404(settings, redis, templates):
    client, image_model = make_client(settings, redis, HAPPY, load_post=missing)
    assert client.post("/post-me", json={"post_id": "nope", "template": "plain"}).status_code == 404
    assert image_model.calls == 0


def test_missing_draft_is_502(settings, redis, templates):
    client, _ = make_client(settings, redis, [call("read_post", "1"), choose(), generate(), done()])
    assert client.post("/post-me", json=PLAIN).status_code == 502


@pytest.mark.parametrize("post_id", ["", "   ", "x" * 101])
def test_bad_post_id_is_422(settings, redis, templates, post_id):
    client, _ = make_client(settings, redis, HAPPY)
    assert client.post("/post-me", json={"post_id": post_id, "template": "plain"}).status_code == 422
    assert used(redis) is None


# --- only the chosen images are sent ---

def test_sends_only_the_template_image_and_chosen_accessories(settings, redis, templates):
    client, image_model = make_client(settings, redis, START + [choose(accessories=["logo"]), generate(), done()])
    assert client.post("/post-me", json=PLAIN).status_code == 200
    texts, images = sent(image_model)
    assert images == [url("templates/plain"), url("accessories/logo")]
    assert "Label of logo." in texts  # each image travels with its label
    # Root and template instructions always go, word for word, whatever the agent wrote.
    assert "teal and orange {not a placeholder}" in texts and "Instructions of plain." in texts
    assert "three tips" in texts
    assert texts.index("teal and orange") < texts.index("Instructions of plain.") < texts.index("three tips")


def test_no_accessories_is_fine(settings, redis, templates):
    client, image_model = make_client(settings, redis, START + [choose(accessories=[]), generate(), done()])
    assert client.post("/post-me", json=PLAIN).status_code == 200
    assert sent(image_model)[1] == [url("templates/plain")]


def test_catalog_splits_required_and_other_accessories(settings, templates):
    from nopitools.post_me.run import load_infographic, visuals_catalog

    catalog = visuals_catalog(load_infographic(templates), "with-mascot")
    required, others = catalog.split("Other accessories")
    assert "mascot: Label of mascot." in required
    assert "wink: Label of wink." in others and "mascot" not in others


def test_agent_sees_root_and_chosen_template_instructions(settings, redis, templates):
    client, _ = make_client(settings, redis, HAPPY)
    app_model = client.app.state.text_model
    assert client.post("/post-me", json=MASCOT).status_code == 200
    system = app_model.system_prompt
    assert "teal and orange {not a placeholder}" in system
    assert "Instructions of with-mascot." in system
    assert "Instructions of plain." not in system  # only the chosen template


# --- the selection step's rules ---

def test_generate_before_choosing_is_refused(settings, redis, templates):
    client, image_model = make_client(settings, redis, START + [generate("4"), done()])
    assert client.post("/post-me", json=PLAIN).status_code == 502
    assert image_model.calls == 0


@pytest.mark.parametrize(
    "bad_choice",
    [
        ["nope"],
        ["wink", "logo", "wink"],  # duplicate
        ["wink", "logo", "sticker", "mascot"],  # over the max of 3
    ],
)
def test_bad_choice_is_refused_and_can_be_corrected(settings, redis, templates, bad_choice):
    script = START + [choose("4", bad_choice), choose("5"), generate("6"), done()]
    client, image_model = make_client(settings, redis, script)
    assert client.post("/post-me", json=PLAIN).status_code == 200
    assert sent(image_model)[1] == [url("templates/plain"), url("accessories/wink")]


def test_the_requested_template_is_used(settings, redis, templates):
    client, image_model = make_client(settings, redis, START + [choose(accessories=[]), generate(), done()])
    r = client.post("/post-me", json=MASCOT)
    assert r.status_code == 200
    texts, images = sent(image_model)
    assert images[0] == url("templates/with-mascot")
    assert "Instructions of with-mascot." in texts and "Instructions of plain." not in texts
    assert r.json()["template"] == "with-mascot"


def test_required_accessories_are_always_included(settings, redis, templates):
    client, image_model = make_client(settings, redis, START + [choose(accessories=["wink"]), generate(), done()])
    r = client.post("/post-me", json=MASCOT)
    assert sent(image_model)[1] == [url("templates/with-mascot"), url("accessories/mascot"), url("accessories/wink")]
    assert r.json()["accessories"] == ["mascot", "wink"]


def test_choosing_a_required_accessory_again_is_fine(settings, redis, templates):
    client, image_model = make_client(settings, redis, START + [choose(accessories=["mascot"]), generate(), done()])
    assert client.post("/post-me", json=MASCOT).json()["accessories"] == ["mascot"]


def test_required_accessories_count_towards_the_max(settings, redis, templates):
    script = START + [choose(accessories=["wink", "logo", "sticker"]), choose("5", accessories=["wink", "logo"]),
                      generate("6"), done()]
    client, image_model = make_client(settings, redis, script)
    assert client.post("/post-me", json=MASCOT).status_code == 200
    assert len(sent(image_model)[1]) == 4  # reference + mascot + 2 chosen


@pytest.mark.parametrize("body", [{"post_id": "42"}, {"post_id": "42", "template": "nope"},
                                  {"post_id": "42", "template": " "}])
def test_missing_or_unknown_template_is_422_and_uses_no_units(settings, redis, templates, body):
    client, _ = make_client(settings, redis, HAPPY)
    r = client.post("/post-me", json=body)
    assert r.status_code == 422
    assert used(redis) is None


def test_unknown_template_lists_the_valid_ones(settings, redis, templates):
    client, _ = make_client(settings, redis, HAPPY)
    detail = client.post("/post-me", json={"post_id": "42", "template": "nope"}).json()["detail"]
    assert "plain" in detail and "with-mascot" in detail


def test_removed_use_field_is_422(settings, redis, templates):
    client, _ = make_client(settings, redis, HAPPY)
    assert client.post("/post-me", json={**PLAIN, "use": ["wink"]}).status_code == 422


def test_unknown_field_is_422_and_uses_no_units(settings, redis, templates):
    # A removed option (like the old `illustration` flag) must fail loudly, not be ignored.
    client, _ = make_client(settings, redis, HAPPY)
    r = client.post("/post-me", json={**PLAIN, "illustration": True})
    assert r.status_code == 422
    assert "illustration" in r.text
    assert used(redis) is None


def test_infographic_before_reading_post_is_refused(settings, redis, templates):
    script = [choose("1"), generate("2"), call("save_draft", "3", text="x"), done()]
    client, image_model = make_client(settings, redis, script)
    assert client.post("/post-me", json=PLAIN).status_code == 502
    assert image_model.calls == 0


def test_infographic_generated_once(settings, redis, templates):
    client, image_model = make_client(settings, redis, START + [choose(), generate(), generate("6"), done()])
    assert client.post("/post-me", json=PLAIN).status_code == 200
    assert image_model.calls == 1


# --- setup problems never cost units ---

@pytest.mark.parametrize("path", ["linkedin.md", "infographic/instructions.md", "infographic/templates"])
def test_missing_template_uses_no_units(settings, redis, templates, path):
    import shutil

    target = templates / path
    shutil.rmtree(target) if target.is_dir() else target.unlink()
    client, _ = make_client(settings, redis, HAPPY)
    r = client.post("/post-me", json=PLAIN)
    assert r.status_code == 500
    assert path.split("/")[-1].split(".")[0] in r.json()["detail"]
    assert used(redis) is None


@pytest.mark.parametrize("old", ["template.md", "references"])
def test_old_layout_is_a_setup_error(settings, redis, templates, old):
    target = templates / "infographic" / old
    target.mkdir() if old == "references" else target.write_text("Old.")
    client, _ = make_client(settings, redis, HAPPY)
    r = client.post("/post-me", json=PLAIN)
    assert r.status_code == 500 and "old layout" in r.json()["detail"]
    assert used(redis) is None


@pytest.mark.parametrize("missing", ["reference.png", "instructions.md"])
def test_incomplete_template_folder_uses_no_units(settings, redis, templates, missing):
    (templates / "infographic" / "templates" / "plain" / missing).unlink()
    client, _ = make_client(settings, redis, HAPPY)
    r = client.post("/post-me", json=PLAIN)
    assert r.status_code == 500 and "templates/plain/" in r.json()["detail"]
    assert used(redis) is None


def test_unlabelled_image_uses_no_units(settings, redis, templates):
    (templates / "infographic" / "accessories" / "wink.md").unlink()
    client, _ = make_client(settings, redis, HAPPY)
    r = client.post("/post-me", json=PLAIN)
    assert r.status_code == 500 and "wink" in r.json()["detail"]
    assert used(redis) is None


def test_required_accessory_that_does_not_exist_uses_no_units(settings, redis, templates):
    write_label(templates / "infographic" / "templates" / "plain" / "instructions.md", "Plain.", ["ghost"])
    client, _ = make_client(settings, redis, HAPPY)
    r = client.post("/post-me", json=PLAIN)
    assert r.status_code == 500 and "ghost" in r.json()["detail"]
    assert used(redis) is None


def test_template_requiring_more_than_the_max_uses_no_units(settings, redis, templates):
    write_label(templates / "infographic" / "templates" / "plain" / "instructions.md", "Plain.",
                ["wink", "logo", "sticker", "mascot"])
    client, _ = make_client(settings, redis, HAPPY)
    r = client.post("/post-me", json=PLAIN)
    assert r.status_code == 500 and "MAX_ACCESSORIES" in r.json()["detail"]
    assert used(redis) is None


def test_missing_directus_config_uses_no_units(settings, redis, templates):
    app = create_app(settings, redis=redis, text_model=FakeToolModel(HAPPY), image_model=FakeImageModel())
    client = TestClient(app, headers={"X-Client-Secret": settings.client_secret})
    r = client.post("/post-me", json=PLAIN)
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
