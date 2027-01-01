import uuid
from typing import Literal
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.state import AgentState
from app.services.rag_service import _get_llm, answer_with_rag

ROUTER_PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        (
            "You are a request router for an Enterprise Knowledge Assistant.\n"
            "Classify the user message into exactly ONE word:\n"
            "- 'general' if it is a greeting, small talk, thank-you, or asks who you are.\n"
            "- 'rag' for any factual question, policy query, summary request, or document lookup.\n"
            "Respond with ONLY 'general' or 'rag'."
        ),
    ),
    ("human", "{question}"),
])

GENERAL_PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        "You are a helpful Enterprise Knowledge Assistant. Respond briefly and politely.",
    ),
    ("human", "{question}"),
])


async def router_node(state: AgentState) -> dict:
    """Determine whether the query needs RAG retrieval or a direct reply."""
    chain = ROUTER_PROMPT | _get_llm() | StrOutputParser()
    raw_decision = (await chain.ainvoke({"question": state["question"]})).strip().lower()
    route: Literal["rag", "general"] = "general" if "general" in raw_decision else "rag"
    return {"route": route}


def route_condition(state: AgentState) -> Literal["rag_node", "general_node"]:
    """Conditional edge function mapping state['route'] to the next node."""
    return "general_node" if state.get("route") == "general" else "rag_node"


async def rag_node(state: AgentState, config: RunnableConfig) -> dict:
    """Execute the grounded RAG pipeline using the request's AsyncSession."""
    db: AsyncSession = config["configurable"]["db"]
    user_id_value = config["configurable"].get("user_id")
    try:
        user_id = uuid.UUID(str(user_id_value)) if user_id_value else None
    except (TypeError, ValueError):
        user_id = None
    reply, citations = await answer_with_rag(
        db,
        state["question"],
        department_id=config["configurable"].get("department_id"),
        is_admin=bool(config["configurable"].get("is_admin")),
        user_id=user_id,
        correlation_id=config["configurable"].get("thread_id"),
    )
    return {
        "reply": reply,
        "citations": citations,
        "agent_used": "rag_agent",
    }


async def general_node(state: AgentState) -> dict:
    """Answer greetings/small talk directly without hitting pgvector."""
    chain = GENERAL_PROMPT | _get_llm() | StrOutputParser()
    reply = await chain.ainvoke({"question": state["question"]})
    return {
        "reply": reply,
        "citations": [],
        "agent_used": "general_agent",
    }


def build_router_graph():
    builder = StateGraph(AgentState)

    builder.add_node("router_node", router_node)
    builder.add_node("rag_node", rag_node)
    builder.add_node("general_node", general_node)

    builder.add_edge(START, "router_node")
    builder.add_conditional_edges(
        "router_node",
        route_condition,
        {"rag_node": "rag_node", "general_node": "general_node"},
    )
    builder.add_edge("rag_node", END)
    builder.add_edge("general_node", END)

    # InMemorySaver for local dev; swap to AsyncPostgresSaver in production
    checkpointer = InMemorySaver()
    return builder.compile(checkpointer=checkpointer)


# Compiled singleton graph
router_graph = build_router_graph()