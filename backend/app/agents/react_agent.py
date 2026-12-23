from typing import Annotated, TypedDict
from langchain_core.messages import BaseMessage, SystemMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from app.agents.tools import AGENT_TOOLS
from app.services.rag_service import _get_llm

REACT_SYSTEM_PROMPT = SystemMessage(
    content=(
        "You are an Enterprise Agentic AI Assistant with access to tools:\n"
        "1. search_documents_tool — search uploaded policies and documents.\n"
        "2. read_only_sql_tool — run safe SELECT queries on app tables.\n"
        "3. get_current_utc_time — get the current UTC date and time.\n"
        "Think step-by-step. Use tools whenever factual or database data is needed. "
        "Cite document sources as [1], [2] when answering from search_documents_tool. "
        "Never fabricate tool outputs."
    )
)


class ReActState(TypedDict):
    # add_messages is a LangGraph reducer that appends new messages instead of overwriting
    messages: Annotated[list[BaseMessage], add_messages]


async def agent_node(state: ReActState) -> dict:
    llm_with_tools = _get_llm().bind_tools(AGENT_TOOLS)
    messages = [REACT_SYSTEM_PROMPT, *state["messages"]]
    response = await llm_with_tools.ainvoke(messages)
    return {"messages": [response]}


def build_react_graph():
    builder = StateGraph(ReActState)

    builder.add_node("agent", agent_node)
    builder.add_node("tools", ToolNode(AGENT_TOOLS))

    builder.add_edge(START, "agent")
    # If LLM emitted tool_calls -> go to "tools"; otherwise -> END
    builder.add_conditional_edges("agent", tools_condition, {"tools": "tools", END: END})
    builder.add_edge("tools", "agent")

    return builder.compile(checkpointer=InMemorySaver())


react_graph = build_react_graph()