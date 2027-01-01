import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from openai import APIStatusError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.react_agent import react_graph
from app.agents.router_graph import router_graph
from app.agents.supervisor_graph import supervisor_graph
from app.db.models import Conversation, Message
from app.db.session import get_db
from app.schemas.chat import ChatRequest, ChatResponse
from langchain_core.messages import HumanMessage
from app.api.dependencies import Principal, get_current_user, require_department


router = APIRouter(prefix="/chat", tags=["Chat"])


def parse_conversation_id(value: str | None) -> uuid.UUID | None:
    if value is None:
        return None
    try:
        return uuid.UUID(value)
    except (TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID",
        ) from exc


@router.post("/multi", response_model=ChatResponse)
async def create_multi_agent_chat_message(
    payload: ChatRequest,
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
) -> ChatResponse:
    if not principal.is_admin and principal.user.department_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A department must be assigned before using chat",
        )
    if payload.conversation_id:
        result = await db.execute(
            select(Conversation).where(
                Conversation.id == parse_conversation_id(payload.conversation_id)
            )
        )
        conversation = result.scalar_one_or_none()
        if not conversation:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found",
            )
        require_department(conversation.department_id, principal)
    else:
        title = payload.message[:60] + ("..." if len(payload.message) > 60 else "")
        conversation = Conversation(title=title, department_id=principal.user.department_id)
        db.add(conversation)
        await db.flush()

    db.add(Message(conversation_id=conversation.id, role="user", content=payload.message))
    await db.flush()

    result = await supervisor_graph.ainvoke(
        {"question": payload.message, "agent_trace": []},
        config={"configurable": {
            "thread_id": str(conversation.id),
            "db": db,
            "department_id": principal.user.department_id,
            "is_admin": principal.is_admin,
            "user_id": str(principal.user.id),
            "roles": principal.roles,
        }},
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
        conversation_id=str(conversation.id),
        reply=reply_text,
        agent_used=trace_label,
        citations=citations,
    )

@router.post("/agent", response_model=ChatResponse)
async def create_agent_chat_message(
    payload: ChatRequest,
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
) -> ChatResponse:
    if not principal.is_admin and principal.user.department_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A department must be assigned before using chat",
        )
    # Reuse or create conversation
    if payload.conversation_id:
        result = await db.execute(
            select(Conversation).where(
                Conversation.id == parse_conversation_id(payload.conversation_id)
            )
        )
        conversation = result.scalar_one_or_none()
        if not conversation:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found",
            )
        require_department(conversation.department_id, principal)
    else:
        title = payload.message[:60] + ("..." if len(payload.message) > 60 else "")
        conversation = Conversation(title=title, department_id=principal.user.department_id)
        db.add(conversation)
        await db.flush()

    db.add(Message(conversation_id=conversation.id, role="user", content=payload.message))
    await db.flush()

    result = await react_graph.ainvoke(
        {"messages": [HumanMessage(content=payload.message)]},
        config={"configurable": {
            "thread_id": str(conversation.id),
            "db": db,
            "department_id": principal.user.department_id,
            "is_admin": principal.is_admin,
            "user_id": str(principal.user.id),
            "roles": principal.roles,
        }},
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
        conversation_id=str(conversation.id),
        reply=final_reply,
        agent_used="react_agent",
        citations=[],
    )


@router.post("", response_model=ChatResponse)
async def create_chat_message(
    payload: ChatRequest,
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(get_current_user),
) -> ChatResponse:
    if not principal.is_admin and principal.user.department_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A department must be assigned before using chat",
        )
    try:
        # 1. Fetch existing conversation or create a new one
        if payload.conversation_id:
            result = await db.execute(
                select(Conversation).where(
                    Conversation.id == parse_conversation_id(payload.conversation_id)
                )
            )
            conversation = result.scalar_one_or_none()
            if not conversation:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Conversation not found",
                )
            require_department(conversation.department_id, principal)
        else:
            title = payload.message[:60] + ("..." if len(payload.message) > 60 else "")
            conversation = Conversation(title=title, department_id=principal.user.department_id)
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
        graph_result = await router_graph.ainvoke(
            {"question": payload.message},
            config={
                "configurable": {
                    "thread_id": str(conversation.id),
                    "db": db,
                    "department_id": principal.user.department_id,
                    "is_admin": principal.is_admin,
                    "user_id": str(principal.user.id),
                    "roles": principal.roles,
                }
            },
        )
        reply_text = graph_result["reply"]
        citations = graph_result.get("citations", [])
        agent_used = graph_result.get("agent_used", "rag_agent")
    except ValueError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except APIStatusError as exc:
        await db.rollback()
        detail = "LLM provider rejected the request."
        if exc.status_code == 403:
            detail = (
                "LLM provider denied access to the configured model. "
                "Enable the model in your provider project or set LLM_MODEL "
                "to an enabled model."
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=detail,
        ) from exc
    except SQLAlchemyError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is unavailable. Start PostgreSQL and retry.",
        ) from exc

    try:
        # 4. Persist assistant message
        assistant_msg = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=reply_text,
            agent_used=agent_used,
        )
        db.add(assistant_msg)
        await db.commit()
    except SQLAlchemyError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is unavailable. Start PostgreSQL and retry.",
        ) from exc

    return ChatResponse(
        conversation_id=str(conversation.id),
        reply=reply_text,
        agent_used=agent_used,
        citations=citations,
    )