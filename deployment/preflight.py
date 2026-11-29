"""Validate production settings without printing credentials or contacting services."""

import argparse
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key.strip()] = value
    return values


def check(values: dict[str, str]) -> list[str]:
    errors: list[str] = []
    domain = values.get("APP_DOMAIN", "")
    if not re.fullmatch(r"(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,63}", domain) or domain.endswith(".example.com"):
        errors.append("APP_DOMAIN must be the actual public hostname without a scheme or port")
    secret = values.get("BETTER_AUTH_SECRET", "")
    if len(secret) < 32 or "replace" in secret.lower():
        errors.append("BETTER_AUTH_SECRET must be a fresh random value of at least 32 characters")

    for name, schemes, tls_key in (
        ("DATABASE_URL", {"postgresql+asyncpg"}, "ssl"),
        ("AUTH_DATABASE_URL", {"postgresql", "postgres"}, "sslmode"),
    ):
        url = urlparse(values.get(name, ""))
        query = parse_qs(url.query)
        if url.scheme not in schemes or not url.hostname or not url.username or not url.password or not url.path.strip("/"):
            errors.append(f"{name} needs a complete direct PostgreSQL URL with user, password and database")
        elif "DIRECT-NEON-HOST" in url.hostname.upper() or "-pooler" in url.hostname:
            errors.append(f"{name} must use the actual direct database endpoint")
        if query.get(tls_key) != ["verify-full"]:
            errors.append(f"{name} must set {tls_key}=verify-full")

    checkpoint = values.get("CHECKPOINT_DATABASE_URL", "")
    if checkpoint:
        url = urlparse(checkpoint)
        if url.scheme not in {"postgresql", "postgres"} or parse_qs(url.query).get("sslmode") != ["verify-full"]:
            errors.append("CHECKPOINT_DATABASE_URL must use a direct psycopg URL with sslmode=verify-full")
    if values.get("LLM_PROVIDER", "mock") == "openai" and not values.get("OPENAI_API_KEY"):
        errors.append("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("env_file", type=Path, help="Private production environment file")
    args = parser.parse_args()
    if not args.env_file.is_file():
        parser.error("Environment file not found")
    errors = check(read_env(args.env_file))
    if errors:
        for error in errors:
            print(f"- {error}")
        raise SystemExit(1)
    print("Production settings passed preflight; credentials were not displayed.")


if __name__ == "__main__":
    main()
