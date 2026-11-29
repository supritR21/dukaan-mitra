"""The asyncpg database URL yields a compatible psycopg checkpoint URL."""

from app.core.config import Settings


def test_ssl_option_is_converted_for_checkpoint_pool():
    settings = Settings(_env_file=None,
        database_url="postgresql+asyncpg://shop:secret@db.example/shop?ssl=require")
    assert settings.checkpoint_url == "postgresql://shop:secret@db.example/shop?sslmode=require"


def test_explicit_checkpoint_url_takes_precedence():
    settings = Settings(_env_file=None, checkpoint_database_url="postgresql://other/db?sslmode=verify-full")
    assert settings.checkpoint_url == "postgresql://other/db?sslmode=verify-full"
