import hashlib
import json
from typing import Any
import redis.asyncio as redis
from app.core.config import get_settings

settings = get_settings()
_redis_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.from_url(settings.redis_url, decode_responses=True)
    return _redis_client


def make_cache_key(prefix: str, value: str) -> str:
    digest = hashlib.sha256(value.strip().lower().encode("utf-8")).hexdigest()[:16]
    return f"{prefix}:{digest}"


async def get_cached_json(key: str) -> Any | None:
    try:
        raw = await get_redis().get(key)
        return json.loads(raw) if raw else None
    except Exception:
        # Fail open: cache outage should never crash the API
        return None


async def set_cached_json(key: str, data: Any, ttl: int | None = None) -> None:
    try:
        await get_redis().set(
            key,
            json.dumps(data),
            ex=ttl or settings.cache_ttl_seconds,
        )
    except Exception:
        pass


async def delete_cached_json(key: str) -> None:
    try:
        await get_redis().delete(key)
    except Exception:
        pass