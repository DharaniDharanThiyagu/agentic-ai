from typing import Literal, TypedDict
from app.schemas.chat import Citation


class AgentState(TypedDict, total=False):
    """Shared state passed between LangGraph nodes."""
    question: str
    route: Literal["rag", "general"]
    reply: str
    agent_used: str
    citations: list[Citation]