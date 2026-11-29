import logging
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.api.v1.router import router as api_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.session import create_engine
from app.modules.assistant.graph import build_graph
from app.modules.assistant.providers import make_provider

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.db_engine = create_engine(settings)
        app.state.session_factory = async_sessionmaker(app.state.db_engine, expire_on_commit=False)
        app.state.redis = Redis.from_url(settings.redis_url, decode_responses=True)
        app.state.checkpoint_pool = AsyncConnectionPool(
            settings.checkpoint_url, min_size=1, max_size=settings.checkpoint_pool_size, open=False,
            kwargs={"autocommit": True, "row_factory": dict_row},
        )
        try:
            await app.state.checkpoint_pool.open(wait=True)
            checkpointer = AsyncPostgresSaver(app.state.checkpoint_pool)
            await checkpointer.setup()
            app.state.assistant_provider = make_provider(settings)
            app.state.assistant_graph = build_graph(app.state.session_factory, app.state.assistant_provider, checkpointer)
            yield
        finally:
            await app.state.checkpoint_pool.close()
            await app.state.redis.aclose()
            await app.state.db_engine.dispose()

    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("Unhandled request error", extra={"request_id": request_id})
            response = JSONResponse(status_code=500, content={"error": "internal_error", "request_id": request_id})
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and response.status_code < 400:
            parts = request.url.path.split("/")
            if len(parts) >= 5 and parts[1:4] == ["api", "v1", "shops"]:
                try:
                    shop_id = UUID(parts[4])
                    await request.app.state.redis.incr(f"analytics:version:{shop_id}")
                except ValueError:
                    pass
                except Exception:
                    logger.warning("Analytics cache invalidation failed", exc_info=True)
        response.headers["X-Request-ID"] = request_id
        return response

    @app.get("/health/live", tags=["system"])
    async def live() -> dict[str, str]:
        return {"status": "alive"}

    @app.get("/health/ready", tags=["system"])
    async def ready(request: Request):
        services: dict[str, str] = {}
        try:
            engine: AsyncEngine = request.app.state.db_engine
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            services["database"] = "ready"
        except Exception:
            logger.warning("Database readiness check failed", exc_info=True)
            services["database"] = "unavailable"

        try:
            redis: Redis = request.app.state.redis
            await redis.ping()
            services["redis"] = "ready"
        except Exception:
            logger.warning("Redis readiness check failed", exc_info=True)
            services["redis"] = "unavailable"

        healthy = all(value == "ready" for value in services.values())
        return JSONResponse(
            status_code=200 if healthy else 503,
            content={"status": "ready" if healthy else "unavailable", "services": services},
        )

    app.include_router(api_router)
    return app


app = create_app()
