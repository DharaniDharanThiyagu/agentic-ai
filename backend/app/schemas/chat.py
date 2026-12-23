import uuid

from pydantic import BaseModel, Field


class Citation(BaseModel):
    index: int
    document_id: uuid.UUID
    filename: str
    chunk_index: int
    similarity: float
    excerpt: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000, description="User prompt")
    conversation_id: str | None = Field(default=None, description="Optional existing thread ID")


class ChatResponse(BaseModel):
    conversation_id: str
    reply: str
    agent_used: str
    citations: list[Citation] = Field(default_factory=list)