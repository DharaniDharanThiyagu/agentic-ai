from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Principal, require_roles
from app.db.models import Conversation, Document, Message, User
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

    return {
        "conversations": conversation_count,
        "messages": message_count,
        "documents": document_count,
        "active_users": active_user_count,
        "token_usage": {
            "tracked": False,
            "message": "Provider token usage is not persisted by the application.",
        },
    }
