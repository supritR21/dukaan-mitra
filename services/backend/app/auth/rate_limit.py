"""Per-user fixed-window API limits backed by Redis."""

from datetime import datetime, timezone

from fastapi import HTTPException, Request


async def enforce_rate_limit(request: Request, user_id: str) -> None:
    path = request.url.path
    if "/assistant/" in path:
        category, limit = "assistant", 30
    elif request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        category, limit = "write", 120
    else:
        category, limit = "read", 600
    now = datetime.now(timezone.utc)
    bucket = int(now.timestamp()) // 60
    key = f"dukaan:rate:{category}:{user_id}:{bucket}"
    pipeline = request.app.state.redis.pipeline(transaction=True)
    pipeline.incr(key)
    pipeline.expire(key, 120)
    count, _ = await pipeline.execute()
    if count > limit:
        raise HTTPException(status_code=429, detail="Request limit reached. Try again shortly.",
                            headers={"Retry-After": str(60 - now.second)})
