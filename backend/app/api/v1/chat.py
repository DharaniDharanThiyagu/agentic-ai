from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.react_agent import react_graph
from app.agents.router_graph import router_graph
from app.agents.supervisor_graph import supervisor_graph
from app.db.models import Conversation, Message
from app.db.session import get_db
from app.schemas.chat import ChatRequest, ChatResponse
from langchain_core.messages import HumanMessage


router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post("/multi", response_model=ChatResponse)
async def create_multi_agent_chat_message(
    payload: ChatRequest,
    db: AsyncSession = Depends(get_db),
) -> ChatResponse:
    if payload.conversation_id:
        result = await db.execute(
            select(Conversation).where(Conversation.id == payload.conversation_id)
        )
        conversation = result.scalar_one_or_none()
        if not conversation:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found",
            )
    else:
        title = payload.message[:60] + ("..." if len(payload.message) > 60 else "")
        conversation = Conversation(title=title)
        db.add(conversation)
        await db.flush()

    db.add(Message(conversation_id=conversation.id, role="user", content=payload.message))
    await db.flush()

    result = await supervisor_graph.ainvoke(
        {"question": payload.message, "agent_trace": []},
        config={"configurable": {"thread_id": str(conversation.id), "db": db}},
    )

    reply_text = result.get("draft_reply", "")
    citations = result.get("citations", [])
    trace_label = " -> ".join(result.get("agent_trace", ["supervisor"]))

    db.add(
        Message(
            conversation_id=conversation.id,
            role="assistant",
            content=reply_text,
            agent_used=trace_label,
        )
    )
    await db.commit()

    return ChatResponse(
        conversation_id=conversation.id,
        reply=reply_text,
        agent_used=trace_label,
        citations=citations,
    )

@router.post("/agent", response_model=ChatResponse)
async def create_agent_chat_message(
    payload: ChatRequest,
    db: AsyncSession = Depends(get_db),
) -> ChatResponse:
    # Reuse or create conversation
    if payload.conversation_id:
        result = await db.execute(
            select(Conversation).where(Conversation.id == payload.conversation_id)
        )
        conversation = result.scalar_one_or_none()
        if not conversation:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found",
            )
    else:
        title = payload.message[:60] + ("..." if len(payload.message) > 60 else "")
        conversation = Conversation(title=title)
        db.add(conversation)
        await db.flush()

    db.add(Message(conversation_id=conversation.id, role="user", content=payload.message))
    await db.flush()

    result = await react_graph.ainvoke(
        {"messages": [HumanMessage(content=payload.message)]},
        config={"configurable": {"thread_id": str(conversation.id), "db": db}},
    )

    final_reply = result["messages"][-1].content
    db.add(
        Message(
            conversation_id=conversation.id,
            role="assistant",
            content=final_reply,
            agent_used="react_agent",
        )
    )
    await db.commit()

    return ChatResponse(
        conversation_id=conversation.id,
        reply=final_reply,
        agent_used="react_agent",
        citations=[],
    )


@router.post("", response_model=ChatResponse)
async def create_chat_message(
    payload: ChatRequest,
    db: AsyncSession = Depends(get_db),
) -> ChatResponse:
    # 1. Fetch existing conversation or create a new one
    if payload.conversation_id:
        result = await db.execute(
            select(Conversation).where(Conversation.id == payload.conversation_id)
        )
        conversation = result.scalar_one_or_none()
        if not conversation:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found",
            )
    else:
        title = payload.message[:60] + ("..." if len(payload.message) > 60 else "")
        conversation = Conversation(title=title)
        db.add(conversation)
        await db.flush()

    # 2. Persist user message
    user_msg = Message(
        conversation_id=conversation.id,
        role="user",
        content=payload.message,
    )
    db.add(user_msg)
    await db.flush()

    # 3. Execute LangGraph router workflow
    try:
        graph_result = await router_graph.ainvoke(
            {"question": payload.message},
            config={
                "configurable": {
                    "thread_id": str(conversation.id),
                    "db": db,
                }
            },
        )
        reply_text = graph_result["reply"]
        citations = graph_result.get("citations", [])
        agent_used = graph_result.get("agent_used", "rag_agent")
    except ValueError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    # 4. Persist assistant message
    assistant_msg = Message(
        conversation_id=conversation.id,
        role="assistant",
        content=reply_text,
        agent_used=agent_used,
    )
    db.add(assistant_msg)
    await db.commit()

    return ChatResponse(
        conversation_id=conversation.id,
        reply=reply_text,
        agent_used=agent_used,
        citations=citations,
    )