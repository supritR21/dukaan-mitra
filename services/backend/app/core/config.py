from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "DukaanMitra API"
    environment: str = "development"
    database_url: str = "postgresql+asyncpg://localhost/dukaan"
    checkpoint_database_url: str | None = None
    db_pool_size: int = 5
    db_max_overflow: int = 5
    checkpoint_pool_size: int = 5
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: str = "http://localhost:3000"
    auth_jwks_url: str = "http://localhost:3000/api/auth/jwks"
    auth_issuer: str = "http://localhost:3000"
    auth_audience: str = "dukaan-mitra-api"
    llm_provider: str = "mock"
    openai_api_key: str | None = None
    openai_model: str = "gpt-6.2-sol"

    @property
    def checkpoint_url(self) -> str:
        if self.checkpoint_database_url:
            return self.checkpoint_database_url
        url = make_url(self.database_url)
        query = dict(url.query)
        ssl = query.pop("ssl", None)
        query.pop("channel_binding", None)
        if ssl:
            query["sslmode"] = ssl
        return url.set(drivername="postgresql", query=query).render_as_string(hide_password=False)

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
