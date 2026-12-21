import uuid
from fastapi import APIRouter
from app.schemas.chat import ChatRequest, ChatResponse

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post("", response_model=ChatResponse)
async def create_chat_message(payload: ChatRequest) -> ChatResponse:
    """Temporary stub endpoint. Will be wired to LangGraph in Phase 8."""
    conv_id = payload.conversation_id or str(uuid.uuid4())
    return ChatResponse(
        conversation_id=conv_id,
        reply=f"Echo from stub agent: {payload.message}",
        agent_used="stub_router",
    )