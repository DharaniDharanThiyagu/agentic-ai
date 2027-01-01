import uuid
from typing import Literal, TypedDict
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.guardrails_service import run_input_guardrails
from app.agents.tools import read_only_sql_tool
from app.schemas.chat import Citation
from app.services.rag_service import _get_llm, answer_with_rag


# --- Structured Output Schemas ---
class SupervisorDecision(BaseModel):
    next_agent: Literal["rag_worker", "sql_worker", "summary_worker"] = Field(
        description=(
            "Choose 'rag_worker' for specific document/policy Q&A, "
            "'sql_worker' for counts/stats/table queries, or "
            "'summary_worker' for executive summaries of uploaded docs."
        )
    )
    reasoning: str = Field(description="Brief reason for selecting this agent.")


class ValidationResult(BaseModel):
    passed: bool = Field(description="True if the answer is clear, safe, and grounded.")
    feedback: str = Field(description="Short note on what is missing or 'OK'.")


# --- Shared Graph State ---
class SupervisorState(TypedDict, total=False):
    question: str
    next_agent: Literal["rag_worker", "sql_worker", "summary_worker"]
    draft_reply: str
    citations: list[Citation]
    validation_passed: bool
    validation_feedback: str
    revision_count: int
    agent_trace: list[str]
    blocked: bool
    redacted_pii: list[str]


# --- Nodes ---
async def supervisor_node(state: SupervisorState) -> dict:
    """Route the user request to the best specialist worker."""
    structured_llm = _get_llm().with_structured_output(SupervisorDecision)
    decision: SupervisorDecision = await structured_llm.ainvoke(
        f"Route this enterprise user request to the right specialist:\n{state['question']}"
    )
    trace = list(state.get("agent_trace", [])) + ["supervisor"]
    return {
        "next_agent": decision.next_agent,
        "revision_count": state.get("revision_count", 0),
        "agent_trace": trace,
    }


def route_to_worker(state: SupervisorState) -> str:
    return state.get("next_agent", "rag_worker")


async def rag_worker(state: SupervisorState, config: RunnableConfig) -> dict:
    """Specialist for grounded Q&A with citations."""
    db: AsyncSession = config["configurable"]["db"]
    question = state["question"]
    if state.get("validation_feedback") and state.get("revision_count", 0) > 0:
        question = f"{question}\n\n[Improve based on reviewer note: {state['validation_feedback']}]"

    user_id_value = config["configurable"].get("user_id")
    try:
        user_id = uuid.UUID(str(user_id_value)) if user_id_value else None
    except (TypeError, ValueError):
        user_id = None
    reply, citations = await answer_with_rag(
        db,
        question,
        department_id=config["configurable"].get("department_id"),
        is_admin=bool(config["configurable"].get("is_admin")),
        user_id=user_id,
        correlation_id=config["configurable"].get("thread_id"),
    )
    trace = list(state.get("agent_trace", [])) + ["rag_worker"]
    return {"draft_reply": reply, "citations": citations, "agent_trace": trace}


async def sql_worker(state: SupervisorState, config: RunnableConfig) -> dict:
    """Specialist for safe, read-only database analytics."""
    classifier = ChatPromptTemplate.from_messages([
        ("system", (
            "Choose exactly one fixed analytics query type for the question. "
            "Use document_count for total document counts, document_status_count "
            "for counts by status, recent_documents for recent document lists, "
            "conversation_count for total conversation counts, and "
            "recent_conversations for recent conversation lists."
        )),
        ("human", "{question}"),
    ])
    query_type = (await (classifier | _get_llm() | StrOutputParser()).ainvoke(
        {"question": state["question"]}
    )).strip()
    allowed = {
        "document_count",
        "document_status_count",
        "recent_documents",
        "conversation_count",
        "recent_conversations",
    }
    if query_type not in allowed:
        query_type = "document_count"

    raw_table = await read_only_sql_tool.ainvoke(
        {"query_type": query_type},
        config=config,
    )

    explain_prompt = ChatPromptTemplate.from_messages([
        ("system", "Summarize these SQL query results clearly and concisely for the user."),
        ("human", "Question: {question}\nFixed query: {sql}\nResults:\n{results}"),
    ])
    reply = await (explain_prompt | _get_llm() | StrOutputParser()).ainvoke(
        {"question": state["question"], "sql": query_type, "results": raw_table}
    )
    trace = list(state.get("agent_trace", [])) + ["sql_worker"]
    return {"draft_reply": reply, "citations": [], "agent_trace": trace}


async def summary_worker(state: SupervisorState, config: RunnableConfig) -> dict:
    """Specialist for concise executive summaries using RAG context."""
    db: AsyncSession = config["configurable"]["db"]
    user_id_value = config["configurable"].get("user_id")
    try:
        user_id = uuid.UUID(str(user_id_value)) if user_id_value else None
    except (TypeError, ValueError):
        user_id = None
    raw_answer, citations = await answer_with_rag(
        db,
        f"Provide a concise 3-5 bullet executive summary for: {state['question']}",
        department_id=config["configurable"].get("department_id"),
        is_admin=bool(config["configurable"].get("is_admin")),
        user_id=user_id,
        correlation_id=config["configurable"].get("thread_id"),
        operation="summary",
    )
    trace = list(state.get("agent_trace", [])) + ["summary_worker"]
    return {"draft_reply": raw_answer, "citations": citations, "agent_trace": trace}


async def validation_node(state: SupervisorState) -> dict:
    """Independent critic checking quality and grounding before responding."""
    validator = _get_llm().with_structured_output(ValidationResult)
    check: ValidationResult = await validator.ainvoke(
        f"Question: {state['question']}\n"
        f"Draft Answer: {state.get('draft_reply', '')}\n"
        f"Citations Found: {len(state.get('citations', []))}\n\n"
        "Pass if the answer directly addresses the question without obvious hallucination "
        "or unsafe instructions. Fail only if clearly incomplete or off-topic."
    )
    revisions = state.get("revision_count", 0) + (0 if check.passed else 1)
    trace = list(state.get("agent_trace", [])) + ["validation_node"]
    return {
        "validation_passed": check.passed,
        "validation_feedback": check.feedback,
        "revision_count": revisions,
        "agent_trace": trace,
    }


def validation_route(state: SupervisorState) -> Literal["rag_worker", "__end__"]:
    if state.get("validation_passed", True) or state.get("revision_count", 0) >= 1:
        return "__end__"
    if state.get("next_agent") == "rag_worker":
        return "rag_worker"
    return "__end__"


def build_supervisor_graph():
    builder = StateGraph(SupervisorState)

    builder.add_node("input_guardrail", input_guardrail_node)
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("rag_worker", rag_worker)
    builder.add_node("sql_worker", sql_worker)
    builder.add_node("summary_worker", summary_worker)
    builder.add_node("validation_node", validation_node)

    builder.add_edge(START, "input_guardrail")
    builder.add_conditional_edges(
        "input_guardrail",
        guardrail_route,
        {"supervisor": "supervisor", "__end__": END},
    )
    builder.add_conditional_edges(
        "supervisor",
        route_to_worker,
        {
            "rag_worker": "rag_worker",
            "sql_worker": "sql_worker",
            "summary_worker": "summary_worker",
        },
    )

    builder.add_edge("rag_worker", "validation_node")
    builder.add_edge("sql_worker", "validation_node")
    builder.add_edge("summary_worker", "validation_node")

    builder.add_conditional_edges(
        "validation_node",
        validation_route,
        {"rag_worker": "rag_worker", "__end__": END},
    )

    return builder.compile(checkpointer=InMemorySaver())

async def input_guardrail_node(state: SupervisorState, config: RunnableConfig) -> dict:
    db: AsyncSession = config["configurable"]["db"]
    user_id_value = config["configurable"].get("user_id")
    try:
        user_id = uuid.UUID(str(user_id_value)) if user_id_value else None
    except (TypeError, ValueError):
        user_id = None
    check = await run_input_guardrails(
        state["question"],
        db=db,
        user_id=user_id,
        correlation_id=config["configurable"].get("thread_id"),
    )
    trace = list(state.get("agent_trace", [])) + ["guardrail"]

    if not check.safe:
        return {
            "blocked": True,
            "draft_reply": (
                f"Request blocked by security policy: {check.blocked_reason}"
            ),
            "citations": [],
            "agent_trace": trace,
        }

    return {
        "blocked": False,
        "question": check.sanitized_text,  # Replaces raw PII before Supervisor runs!
        "redacted_pii": check.redacted_pii_types,
        "agent_trace": trace,
    }


def guardrail_route(state: SupervisorState) -> Literal["supervisor", "__end__"]:
    return "__end__" if state.get("blocked") else "supervisor"


supervisor_graph = build_supervisor_graph()