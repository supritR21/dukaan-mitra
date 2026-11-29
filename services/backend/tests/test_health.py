from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(autouse=True)
def fake_assistant_checkpoint():
    """Health checks do not require a live PostgreSQL checkpoint pool."""
    with patch("app.main.AsyncConnectionPool") as pool, patch("app.main.AsyncPostgresSaver") as saver, \
         patch("app.main.build_graph"):
        pool.return_value.open = AsyncMock()
        pool.return_value.close = AsyncMock()
        saver.return_value.setup = AsyncMock()
        yield


class FakeConnection:
    async def execute(self, _statement):
        return None


class FakeEngine:
    @asynccontextmanager
    async def connect(self):
        yield FakeConnection()


class FakeRedis:
    def __init__(self, available: bool):
        self.available = available

    async def ping(self):
        if not self.available:
            raise ConnectionError("Redis unavailable")
        return True


def test_liveness_and_api_version() -> None:
    with TestClient(app) as client:
        assert client.get("/health/live").json() == {"status": "alive"}
        response = client.get("/api/v1/status")
        assert response.status_code == 200
        assert response.json()["phase"] == "testing-and-security"


def test_readiness_reports_healthy_dependencies() -> None:
    with TestClient(app) as client:
        with patch.object(client.app.state, "db_engine", FakeEngine()), patch.object(
            client.app.state, "redis", FakeRedis(available=True)
        ):
            response = client.get("/health/ready")
        assert response.status_code == 200
        assert response.json() == {
            "status": "ready",
            "services": {"database": "ready", "redis": "ready"},
        }


def test_readiness_reports_redis_failure() -> None:
    with TestClient(app) as client:
        with patch.object(client.app.state, "db_engine", FakeEngine()), patch.object(
            client.app.state, "redis", FakeRedis(available=False)
        ):
            response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["services"] == {"database": "ready", "redis": "unavailable"}
