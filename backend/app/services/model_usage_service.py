import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ModelUsage


def extract_model_usage(response: Any) -> dict[str, int | bool]:
    usage = getattr(response, "usage_metadata", None)
    if isinstance(usage, dict):
        input_tokens = usage.get("input_tokens")
        output_tokens = usage.get("output_tokens")
        total_tokens = usage.get("total_tokens")
    else:
        usage = {}
        input_tokens = None
        output_tokens = None
        total_tokens = None

    response_metadata = getattr(response, "response_metadata", None)
    if isinstance(response_metadata, dict):
        provider_usage = response_metadata.get("token_usage")
        if not isinstance(provider_usage, dict):
            provider_usage = response_metadata.get("usage")
        if isinstance(provider_usage, dict):
            input_tokens = input_tokens or provider_usage.get("prompt_tokens")
            output_tokens = output_tokens or provider_usage.get("completion_tokens")
            total_tokens = total_tokens or provider_usage.get("total_tokens")

    input_count = int(input_tokens or 0)
    output_count = int(output_tokens or 0)
    reported_total = int(total_tokens or 0)
    available = bool(input_tokens is not None or output_tokens is not None or total_tokens is not None)
    total_count = reported_total or (input_count + output_count if available else 0)
    return {
        "usage_available": available,
        "input_tokens": input_count,
        "output_tokens": output_count,
        "total_tokens": total_count,
    }


async def record_model_usage(
    db: AsyncSession,
    *,
    response: Any,
    model: str,
    operation: str,
    user_id: uuid.UUID | None = None,
    correlation_id: str | None = None,
    request_id: str | None = None,
) -> ModelUsage:
    if request_id:
        existing = await db.execute(
            select(ModelUsage).where(ModelUsage.request_id == request_id)
        )
        record = existing.scalar_one_or_none()
        if record:
            return record

    usage = extract_model_usage(response)
    record = ModelUsage(
        model=model,
        input_tokens=int(usage["input_tokens"]),
        output_tokens=int(usage["output_tokens"]),
        total_tokens=int(usage["total_tokens"]),
        usage_available=bool(usage["usage_available"]),
        operation=operation,
        user_id=user_id,
        correlation_id=correlation_id,
        request_id=request_id,
    )
    db.add(record)
    await db.flush()
    return record
