import asyncio
import json
import uuid

from sqlalchemy import select

import app.services.cache_service as cache_service
import app.services.rag_service as rag_service
from app.db.models import Document
from tests.conftest import seed_authorization_data


class FakeRedis:
    def __init__(self, entries):
        self.entries = entries
        self.deleted = []

    async def scan_iter(self, match=None):
        for key in list(self.entries):
            yield key

    async def get(self, key):
        return self.entries.get(key)

    async def delete(self, key):
        self.deleted.append(key)
        self.entries.pop(key, None)


def test_invalidate_document_cache_removes_dependent_entry(monkeypatch):
    document_id = str(uuid.uuid4())
    entry = json.dumps({
        "embedding": [1.0, 0.0],
        "reply": "old answer",
        "citations": [{"document_id": document_id}],
    })
    fake = FakeRedis({"rag_semantic:dept:query": entry})
    monkeypatch.setattr(cache_service, "get_redis", lambda: fake)

    result = asyncio.run(cache_service.invalidate_document_cache({document_id}))
    assert result["redis_available"] is True
    assert result["deleted_keys"] == 1
    assert fake.deleted == ["rag_semantic:dept:query"]


def test_failed_deletion_has_no_cache_invalidation():
    document_id = str(uuid.uuid4())
    result = asyncio.run(
        cache_service.invalidate_document_cache(set())
    )
    assert result["deleted_keys"] == 0


def test_redis_unavailable_does_not_crash_invalidation(monkeypatch):
    def unavailable():
        raise RuntimeError("redis unavailable")

    monkeypatch.setattr(cache_service, "get_redis", unavailable)
    result = asyncio.run(cache_service.invalidate_document_cache({"document-id"}))
    assert result["redis_available"] is False
    assert result["deleted_keys"] == 0


def test_redis_unavailable_does_not_crash_chat_cache(monkeypatch):
    def unavailable():
        raise RuntimeError("redis unavailable")

    monkeypatch.setattr(cache_service, "get_redis", unavailable)
    assert asyncio.run(cache_service.get_cached_json("rag:scope")) is None
    assert asyncio.run(cache_service.set_cached_json("rag:scope", {"reply": "ok"})) is None


def test_semantic_cache_rejects_deleted_document(monkeypatch, authorization_client):
    client, sessionmaker = authorization_client
    ids = asyncio.run(seed_authorization_data(sessionmaker))

    async def deleted_entry_lookup():
        async with sessionmaker() as db:
            deleted = (
                await db.execute(
                    select(Document).where(Document.filename == "deleted.txt")
                )
            ).scalar_one()
            entry = json.dumps({
                "embedding": [1.0, 0.0],
                "reply": "stale deleted answer",
                "citations": [{"document_id": str(deleted.id)}],
            })
            fake = FakeRedis({"rag_semantic:dept:query": entry})
            monkeypatch.setattr(rag_service, "get_redis", lambda: fake)

            async def embed(_question):
                return [1.0, 0.0]

            monkeypatch.setattr(rag_service, "embed_query", embed)
            return await rag_service.semantic_cache_lookup(
                db,
                "leave policy",
                ids["dept_a"],
                False,
            )

    assert asyncio.run(deleted_entry_lookup()) is None


def test_semantic_cache_department_isolation(monkeypatch, authorization_client):
    client, sessionmaker = authorization_client
    ids = asyncio.run(seed_authorization_data(sessionmaker))

    async def cross_department_lookup():
        async with sessionmaker() as db:
            dept_b_document = (
                await db.execute(
                    select(Document).where(Document.filename == "b.txt")
                )
            ).scalar_one()
            entry = json.dumps({
                "embedding": [1.0, 0.0],
                "reply": "department B answer",
                "citations": [{"document_id": str(dept_b_document.id)}],
            })
            fake = FakeRedis({"rag_semantic:dept_a:query": entry})
            monkeypatch.setattr(rag_service, "get_redis", lambda: fake)

            async def embed(_question):
                return [1.0, 0.0]

            monkeypatch.setattr(rag_service, "embed_query", embed)
            return await rag_service.semantic_cache_lookup(
                db,
                "department B policy",
                ids["dept_a"],
                False,
            )

    assert asyncio.run(cross_department_lookup()) is None
