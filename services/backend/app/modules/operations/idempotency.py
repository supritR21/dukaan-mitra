import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.operations.models import IdempotencyRecord


def json_value(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


async def run_once(
    session: AsyncSession,
    shop_id: UUID,
    operation: str,
    key: str,
    request: BaseModel | dict,
    action: Callable[[], Awaitable[dict]],
) -> dict:
    if not key or len(key) > 120:
        raise HTTPException(status_code=400, detail="Provide an Idempotency-Key of at most 120 characters")
    body = request.model_dump(mode="json") if isinstance(request, BaseModel) else json_value(request)
    fingerprint = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()

    # Serialize requests using the same key before checking for a prior result. Without
    # this lock, two simultaneous retries could both reach the business action.
    scope = f"{shop_id}:{operation}:{key}".encode()
    lock_id = int.from_bytes(hashlib.sha256(scope).digest()[:8], "big", signed=True)
    await session.execute(text("SELECT pg_advisory_xact_lock(CAST(:lock_id AS BIGINT))"),
                          {"lock_id": lock_id})

    async def existing_response() -> dict | None:
        record = await session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.shop_id == shop_id,
                IdempotencyRecord.operation == operation,
                IdempotencyRecord.key == key,
            )
        )
        if record is None:
            return None
        if record.request_hash != fingerprint:
            raise HTTPException(status_code=409, detail="Idempotency-Key was used with different data")
        return record.response

    prior = await existing_response()
    if prior is not None:
        return prior
    try:
        result = json_value(await action())
        session.add(IdempotencyRecord(
            shop_id=shop_id, operation=operation, key=key,
            request_hash=fingerprint, response=result,
        ))
        # The assistant executes several business tools in one transaction. Its
        # session defers the commit until every step and audit row is ready.
        if session.info.get("defer_commit"):
            await session.flush()
        else:
            await session.commit()
        return result
    except IntegrityError as exc:
        await session.rollback()
        prior = await existing_response()
        if prior is not None:
            return prior
        raise exc
    except Exception:
        await session.rollback()
        raise
