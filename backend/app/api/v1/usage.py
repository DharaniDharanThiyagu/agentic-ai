from fastapi import APIRouter, Depends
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

    token_totals = (
        await db.execute(
            select(
                func.coalesce(func.sum(ModelUsage.input_tokens), 0),
                func.coalesce(func.sum(ModelUsage.output_tokens), 0),
                func.coalesce(func.sum(ModelUsage.total_tokens), 0),
                func.count(ModelUsage.id),
            )
        )
    ).one()

    model_rows = (
        await db.execute(
            select(
                ModelUsage.model,
                func.coalesce(func.sum(ModelUsage.input_tokens), 0),
                func.coalesce(func.sum(ModelUsage.output_tokens), 0),
                func.coalesce(func.sum(ModelUsage.total_tokens), 0),
            )
            .group_by(ModelUsage.model)
            .order_by(func.sum(ModelUsage.total_tokens).desc())
        )
    ).all()

    day_rows = (
        await db.execute(
            select(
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
