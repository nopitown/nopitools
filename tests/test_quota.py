import asyncio
from datetime import date

import fakeredis
import pytest
import redis.asyncio as aioredis

from nopitools.core import quota
from nopitools.core.quota import QuotaExceeded, QuotaUnavailable, reserve


@pytest.fixture
def r():
    return fakeredis.FakeAsyncRedis()


def run(coro):
    return asyncio.run(coro)


def test_per_ip_limit(r, settings):
    async def go():
        await reserve(r, settings, "a", 3)
        with pytest.raises(QuotaExceeded):
            await reserve(r, settings, "a", 1)

    run(go())


def test_total_limit_across_ips(r, settings):
    async def go():
        await reserve(r, settings, "a", 3)
        await reserve(r, settings, "b", 2)
        with pytest.raises(QuotaExceeded):
            await reserve(r, settings, "c", 1)

    run(go())


def test_oversized_request_consumes_nothing(r, settings):
    async def go():
        with pytest.raises(QuotaExceeded):
            await reserve(r, settings, "a", 4)
        await reserve(r, settings, "a", 3)

    run(go())


def test_new_utc_day_resets(r, settings, monkeypatch):
    async def go():
        monkeypatch.setattr(quota, "utc_today", lambda: date(2026, 1, 1))
        await reserve(r, settings, "a", 3)
        monkeypatch.setattr(quota, "utc_today", lambda: date(2026, 1, 2))
        await reserve(r, settings, "a", 3)

    run(go())


def test_counters_expire(r, settings):
    async def go():
        await reserve(r, settings, "a", 1)
        for key in await r.keys("quota:*"):
            assert 0 < await r.ttl(key) <= 48 * 3600

    run(go())


def test_later_reservation_keeps_ttl(r, settings):
    async def go():
        await reserve(r, settings, "a", 1)
        keys = await r.keys("quota:*")
        assert len(keys) == 2
        for key in keys:
            await r.expire(key, 100)
        await reserve(r, settings, "a", 1)
        for key in keys:
            assert 0 < await r.ttl(key) <= 100

    run(go())


def test_redis_down_raises_unavailable(settings):
    class Down:
        async def eval(self, *a, **k):
            raise aioredis.ConnectionError("down")

    with pytest.raises(QuotaUnavailable):
        run(reserve(Down(), settings, "a", 1))


def test_api_maps_errors(settings):
    from fastapi.testclient import TestClient
    from nopitools.api import create_app

    class Down:
        async def eval(self, *a, **k):
            raise aioredis.ConnectionError("down")

    app = create_app(settings, redis=fakeredis.FakeAsyncRedis())

    @app.post("/_spend/{n}")
    async def spend(n: int):
        await reserve(app.state.redis, settings, "x", n)
        return {}

    c = TestClient(app, headers={"X-Client-Secret": settings.client_secret})
    assert c.post("/_spend/4").status_code == 429
    app.state.redis = Down()
    assert c.post("/_spend/1").status_code == 503
