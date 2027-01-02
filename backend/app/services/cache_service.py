import hashlib
import json
import logging
from typing import Any
import redis.asyncio as redis
from app.core.config import get_settings

settings = get_settings()
_redis_client: redis.Redis | None = None
logger = logging.getLogger(__name__)


def get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=1,
            socket_timeout=1,
            retry_on_timeout=False,
        )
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
        logger.warning("Redis read failed; using database-backed cache fallback")
        return None


async def set_cached_json(key: str, data: Any, ttl: int | None = None) -> None:
    try:
        await get_redis().set(
            key,
            json.dumps(data),
            ex=ttl or settings.cache_ttl_seconds,
        )
    except Exception:
        logger.warning("Redis write failed; continuing without cache")


async def delete_cached_json(key: str) -> None:
    try:
        await get_redis().delete(key)
    except Exception:
        logger.warning("Redis invalidation failed; cache entries may remain until TTL")


async def invalidate_document_cache(document_ids: set[str]) -> dict:
    """Invalidate all semantic cache entries that cite one of the changed documents."""
    normalized = {str(document_id) for document_id in document_ids if document_id}
    if not normalized:
        return {"deleted_keys": 0, "redis_available": False}
    deleted_keys = 0
    try:
        redis_client = get_redis()
        async for key in redis_client.scan_iter(match="rag_semantic:*"):
            raw = await redis_client.get(key)
            if not raw:
                continue
            try:
                entry = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                continue
            cached_document_ids = {
                str(item.get("document_id"))
                for item in entry.get("citations", [])
                if isinstance(item, dict) and item.get("document_id")
            }
            if cached_document_ids & normalized:
                await redis_client.delete(key)
                deleted_keys += 1
        logger.info(
            "Invalidated %s semantic cache entries for documents=%s",
            deleted_keys,
            sorted(normalized),
        )
        return {"deleted_keys": deleted_keys, "redis_available": True}
    except Exception:
        logger.warning(
            "Redis document-cache invalidation failed for documents=%s",
            sorted(normalized),
            exc_info=True,
        )
        return {"deleted_keys": 0, "redis_available": False}