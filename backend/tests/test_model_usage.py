import asyncio

from sqlalchemy import select

from app.db.models import ModelUsage
from app.services.model_usage_service import extract_model_usage, record_model_usage


class FakeResponse:
    usage_metadata = {
        "input_tokens": 120,
        "output_tokens": 35,
        "total_tokens": 155,
    }


class UnavailableResponse:
    usage_metadata = None
    response_metadata = {}


def test_extract_model_usage_does_not_fabricate_counts():
    usage = extract_model_usage(UnavailableResponse())
    assert usage == {
        "usage_available": False,
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
    }


def test_usage_request_id_prevents_duplicate_records(authorization_client):
    client, sessionmaker = authorization_client

    async def record_twice():
        async with sessionmaker() as db:
            await record_model_usage(
                db,
                response=FakeResponse(),
                model="test-model",
                operation="rag_answer",
                request_id="request-unique-1",
            )
            await record_model_usage(
                db,
                response=FakeResponse(),
                model="test-model",
                operation="rag_answer",
                request_id="request-unique-1",
            )
            await db.commit()
            rows = (await db.execute(select(ModelUsage))).scalars().all()
            return [(row.request_id, row.total_tokens, row.operation) for row in rows]

    rows = asyncio.run(record_twice())
    assert rows == [("request-unique-1", 155, "rag_answer")]
