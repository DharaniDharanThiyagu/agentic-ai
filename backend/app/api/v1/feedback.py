import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Feedback, Message
from app.db.session import get_db

router = APIRouter(prefix="/feedback", tags=["Feedback"])


class FeedbackRequest(BaseModel):
    message_id: uuid.UUID
    rating: int = Field(..., ge=-1, le=1, description="1 for helpful, -1 for unhelpful")
    comment: str | None = Field(default=None, max_length=1000)


@router.post("", status_code=status.HTTP_201_CREATED)
async def submit_feedback(
    payload: FeedbackRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    msg = await db.get(Message, payload.message_id)
    if not msg:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Message not found",
        )

    entry = Feedback(
        message_id=payload.message_id,
        rating=payload.rating,
        comment=payload.comment,
    )
    db.add(entry)
    await db.commit()
    return {"status": "recorded", "message_id": str(payload.message_id), "rating": payload.rating}