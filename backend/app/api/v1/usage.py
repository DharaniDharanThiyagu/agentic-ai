from datetime import date, datetime, time
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Principal, require_roles
from app.db.models import Conversation, Document, Message, ModelUsage, User
from app.db.session import get_db

router = APIRouter(prefix="/usage", tags=["Usage"])


@router.get("/summary")
async def usage_summary(
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(require_roles("admin")),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    model: str | None = Query(default=None),
) -> dict:
    conversation_count = (
        await db.execute(select(func.count()).select_from(Conversation))
    ).scalar_one()
    message_count = (
        await db.execute(select(func.count()).select_from(Message))
    ).scalar_one()
    document_count = (
        await db.execute(
            select(func.count()).select_from(Document).where(Document.is_deleted.is_(False))
        )
    ).scalar_one()
    active_user_count = (
        await db.execute(
            select(func.count()).select_from(User).where(User.is_active.is_(True))
        )
    ).scalar_one()

    usage_query = select(ModelUsage)
    if date_from:
        usage_query = usage_query.where(
            ModelUsage.created_at >= datetime.combine(date_from, time.min)
        )
    if date_to:
        usage_query = usage_query.where(
            ModelUsage.created_at <= datetime.combine(date_to, time.max)
        )
    if model:
        usage_query = usage_query.where(ModelUsage.model == model)

    base_usage = usage_query.with_only_columns(
        func.coalesce(func.sum(ModelUsage.input_tokens), 0),
        func.coalesce(func.sum(ModelUsage.output_tokens), 0),
        func.coalesce(func.sum(ModelUsage.total_tokens), 0),
        func.count(ModelUsage.id),
        func.count(ModelUsage.id).filter(ModelUsage.usage_available.is_(True)),
        func.count(ModelUsage.id).filter(ModelUsage.usage_available.is_(False)),
    ).order_by(None)
    token_totals = (await db.execute(base_usage)).one()

    rag_usage_query = usage_query.with_only_columns(
        func.coalesce(func.sum(ModelUsage.input_tokens), 0),
        func.coalesce(func.sum(ModelUsage.output_tokens), 0),
        func.coalesce(func.sum(ModelUsage.total_tokens), 0),
        func.count(ModelUsage.id),
    ).where(ModelUsage.operation == "rag_answer").order_by(None)
    rag_totals = (await db.execute(rag_usage_query)).one()

    model_rows = (
        await db.execute(
            usage_query.with_only_columns(
                ModelUsage.model,
                func.coalesce(func.sum(ModelUsage.input_tokens), 0),
                func.coalesce(func.sum(ModelUsage.output_tokens), 0),
                func.coalesce(func.sum(ModelUsage.total_tokens), 0),
            ).where(ModelUsage.model.is_not(None))
            .group_by(ModelUsage.model)
            .order_by(func.sum(ModelUsage.total_tokens).desc())
        )
    ).all()

    day_rows = (
        await db.execute(
            usage_query.with_only_columns(
                func.date(ModelUsage.created_at),
                func.coalesce(func.sum(ModelUsage.input_tokens), 0),
                func.coalesce(func.sum(ModelUsage.output_tokens), 0),
                func.coalesce(func.sum(ModelUsage.total_tokens), 0),
            )
            .group_by(func.date(ModelUsage.created_at))
            .order_by(func.date(ModelUsage.created_at).desc())
            .limit(14)
        )
    ).all()

    operation_rows = (
        await db.execute(
            usage_query.with_only_columns(
                ModelUsage.operation,
                func.count(ModelUsage.id),
                func.coalesce(func.sum(ModelUsage.input_tokens), 0),
                func.coalesce(func.sum(ModelUsage.output_tokens), 0),
                func.coalesce(func.sum(ModelUsage.total_tokens), 0),
            )
            .group_by(ModelUsage.operation)
            .order_by(func.sum(ModelUsage.total_tokens).desc())
        )
    ).all()

    return {
        "conversations": conversation_count,
        "messages": message_count,
        "documents": document_count,
        "active_users": active_user_count,
        "token_usage": {
            "tracked": int(token_totals[2]) > 0,
            "input_tokens": int(token_totals[0]),
            "output_tokens": int(token_totals[1]),
            "total_tokens": int(token_totals[2]),
            "requests": int(token_totals[3]),
            "available_requests": int(token_totals[4]),
            "unavailable_requests": int(token_totals[5]),
            "rag_answer": {
                "input_tokens": int(rag_totals[0]),
                "output_tokens": int(rag_totals[1]),
                "total_tokens": int(rag_totals[2]),
                "requests": int(rag_totals[3]),
            },
            "by_operation": [
                {
                    "operation": operation,
                    "requests": int(requests),
                    "input_tokens": int(input_tokens),
                    "output_tokens": int(output_tokens),
                    "total_tokens": int(total_tokens),
                }
                for operation, requests, input_tokens, output_tokens, total_tokens in operation_rows
            ],
            "by_model": [
                {
                    "model": model,
                    "input_tokens": int(input_tokens),
                    "output_tokens": int(output_tokens),
                    "total_tokens": int(total_tokens),
                }
                for model, input_tokens, output_tokens, total_tokens in model_rows
            ],
            "daily": [
                {
                    "date": str(day),
                    "input_tokens": int(input_tokens),
                    "output_tokens": int(output_tokens),
                    "total_tokens": int(total_tokens),
                }
                for day, input_tokens, output_tokens, total_tokens in reversed(day_rows)
            ],
        },
    }
