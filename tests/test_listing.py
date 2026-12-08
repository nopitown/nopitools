import fakeredis
from fastapi.testclient import TestClient

from nopitools.api import create_app

from .fakes import FakeImageModel, FakeToolModel, call, done, png_bytes
from .test_post_me import HAPPY, found, templates  # noqa: F401  (fixture)


def client_for(settings, script, **kw):
    app = create_app(
        settings, redis=fakeredis.FakeAsyncRedis(), text_model=FakeToolModel(script),
        image_model=FakeImageModel(), post_loader=found, **kw,
    )
    return TestClient(app, headers={"X-Client-Secret": settings.client_secret})


def make_icon(settings, variation):
    c = client_for(settings, [call("generate_icon", variation_index=0, prompt="p"), done()])
    r = c.post("/icon-me", files={"illustration": ("a.png", png_bytes(), "image/png")}, data={"variations": [variation]})
    assert r.status_code == 200
    return r.json()


def test_lists_icon_runs_newest_first(settings):
    first = make_icon(settings, "waving")
    second = make_icon(settings, "sleeping")
    runs = client_for(settings, []).get("/icon-me").json()["runs"]
    assert [r["variations"] for r in runs] == [["sleeping"], ["waving"]]
    assert runs[0]["files"] == second["files"] and runs[1]["files"] == first["files"]
    assert runs[0]["created_at"] >= runs[1]["created_at"]


def test_failed_runs_are_not_listed(settings):
    c = client_for(settings, [done("no")])
    c.post("/icon-me", files={"illustration": ("a.png", png_bytes(), "image/png")}, data={"variations": ["x"]})
    assert client_for(settings, []).get("/icon-me").json() == {"runs": []}


def test_lists_post_runs(settings, templates):
    made = client_for(settings, HAPPY).post("/post-me", json={"post_id": "42"}).json()
    runs = client_for(settings, []).get("/post-me").json()["runs"]
    assert len(runs) == 1
    assert runs[0]["post_id"] == "42"
    assert runs[0]["draft_file"] == made["draft_file"]
    assert runs[0]["infographic_file"] == made["infographic_file"]


def test_empty_when_nothing_generated(settings):
    c = client_for(settings, [])
    assert c.get("/icon-me").json() == {"runs": []}
    assert c.get("/post-me").json() == {"runs": []}


def test_limit(settings):
    for v in ("a", "b", "c"):
        make_icon(settings, v)
    c = client_for(settings, [])
    assert len(c.get("/icon-me?limit=2").json()["runs"]) == 2
    assert c.get("/icon-me?limit=0").status_code == 422
    assert c.get("/icon-me?limit=201").status_code == 422


def test_listing_needs_secret_and_uses_no_units(settings):
    app = create_app(settings, redis=fakeredis.FakeAsyncRedis())
    assert TestClient(app).get("/icon-me").status_code == 403
    c = TestClient(app, headers={"X-Client-Secret": settings.client_secret})
    for _ in range(settings.daily_limit_per_ip + 2):
        assert c.get("/post-me").status_code == 200
