import asyncio
from datetime import date
from types import SimpleNamespace
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
from fastapi import HTTPException

from app.main import create_app
from app.modules.finance import analytics_router


class FakeRedis:
    def __init__(self):
        self.values = {}

    async def get(self, key):
        return self.values.get(key)

    async def set(self, key, value, ex):
        assert ex == 60
        self.values[key] = value

    async def incr(self, key):
        self.values[key] = str(int(self.values.get(key, "0")) + 1)


def test_summary_cache_is_scoped_and_invalidated(monkeypatch):
    redis = FakeRedis()
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(redis=redis)))
    calls = []

    async def calculate(_session, shop_id, _start, _end, category_id):
        calls.append((shop_id, category_id))
        return {"sales_count": len(calls)}

    monkeypatch.setattr(analytics_router, "calculate_summary", calculate)
    shop_id, other_shop = uuid4(), uuid4()
    category_id = uuid4()

    async def summary(shop, category=None):
        return await analytics_router.analytics_summary(
            shop, request, date(2026, 1, 1), date(2026, 1, 31), category, None, None,
        )

    async def verify():
        assert await summary(shop_id) == {"sales_count": 1}
        assert await summary(shop_id) == {"sales_count": 1}
        assert await summary(shop_id, category_id) == {"sales_count": 2}
        assert await summary(other_shop) == {"sales_count": 3}
        await redis.incr(f"analytics:version:{shop_id}")
        assert await summary(shop_id) == {"sales_count": 4}
        assert len(calls) == 4

    asyncio.run(verify())


def test_successful_shop_write_bumps_cache_version():
    redis = FakeRedis()
    app = create_app()
    app.state.redis = redis
    shop_id = uuid4()

    @app.post("/api/v1/shops/{shop_id}/test-write")
    async def test_write(shop_id: str):
        return {"shop_id": shop_id}

    @app.post("/api/v1/shops/{shop_id}/test-fail")
    async def test_fail(shop_id: str):
        raise HTTPException(status_code=409, detail=f"No write for {shop_id}")

    async def make_request():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            success = await client.post(f"/api/v1/shops/{shop_id}/test-write")
            failure = await client.post(f"/api/v1/shops/{shop_id}/test-fail")
            return success, failure

    response, failure = asyncio.run(make_request())
    assert response.status_code == 200
    assert failure.status_code == 409
    assert redis.values[f"analytics:version:{shop_id}"] == "1"


def test_summary_still_works_when_redis_is_unavailable(monkeypatch):
    class FailingRedis:
        async def get(self, _key):
            raise ConnectionError("Redis unavailable")

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(redis=FailingRedis())))
    calls = []

    async def calculate(*_args):
        calls.append(1)
        return {"sales_count": len(calls)}

    monkeypatch.setattr(analytics_router, "calculate_summary", calculate)

    async def verify():
        args = (uuid4(), request, date(2026, 1, 1), date(2026, 1, 31), None, None, None)
        assert await analytics_router.analytics_summary(*args) == {"sales_count": 1}
        assert await analytics_router.analytics_summary(*args) == {"sales_count": 2}

    asyncio.run(verify())
