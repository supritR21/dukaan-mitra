"""Authenticated API limits are scoped to a user and request category."""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.auth.rate_limit import enforce_rate_limit


class FakePipeline:
    def __init__(self, counts: dict[str, int]):
        self.counts = counts
        self.key = ""

    def incr(self, key: str):
        self.key = key
        return self

    def expire(self, _key: str, _seconds: int):
        return self

    async def execute(self):
        self.counts[self.key] = self.counts.get(self.key, 0) + 1
        return [self.counts[self.key], True]


class FakeRedis:
    def __init__(self):
        self.counts: dict[str, int] = {}

    def pipeline(self, transaction: bool):
        assert transaction
        return FakePipeline(self.counts)


def test_assistant_limit_is_per_user_and_does_not_limit_other_routes():
    redis = FakeRedis()
    request = SimpleNamespace(method="POST", url=SimpleNamespace(path="/api/v1/shops/1/assistant/conversations"),
                              app=SimpleNamespace(state=SimpleNamespace(redis=redis)))

    async def check():
        for _ in range(30):
            await enforce_rate_limit(request, "owner")
        with pytest.raises(HTTPException) as error:
            await enforce_rate_limit(request, "owner")
        assert error.value.status_code == 429
        assert int(error.value.headers["Retry-After"]) > 0
        await enforce_rate_limit(request, "employee")
        request.url.path = "/api/v1/shops/1/products"
        await enforce_rate_limit(request, "owner")

    asyncio.run(check())
