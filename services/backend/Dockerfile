FROM python:3.11-slim AS builder

WORKDIR /build

COPY services/backend/pyproject.toml ./
COPY services/backend/requirements.lock ./

RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.lock

COPY services/backend/app ./app

RUN pip wheel --no-cache-dir --no-deps --wheel-dir /wheels .

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    SSL_CERT_DIR=/etc/ssl/certs

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && update-ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system app && useradd --system --gid app app

COPY --from=builder /wheels /wheels
COPY --from=builder /build/requirements.lock /app/requirements.lock

RUN pip install --no-cache-dir --no-index --find-links=/wheels -r /app/requirements.lock dukaan-mitra-backend \
    && rm -rf /wheels

COPY services/backend/alembic.ini /app/alembic.ini
COPY services/backend/migrations /app/migrations

USER app

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]