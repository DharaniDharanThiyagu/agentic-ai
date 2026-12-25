from typing import Literal, TypedDict
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class HITLState(TypedDict, total=False):
    action: str
    target_id: str
    reason: str
    approved: bool
    status: str


async def propose_action_node(state: HITLState) -> dict:
    """Prepare the sensitive action details for human review."""
    return {
        "status": "awaiting_approval",
        "reason": f"Requested '{state['action']}' on target '{state['target_id']}'.",
    }


async def approval_node(state: HITLState) -> dict:
    """Pause the graph until a human approves or rejects."""
    decision = interrupt({
        "action": state["action"],
        "target_id": state["target_id"],
        "message": f"Approve action '{state['action']}' on '{state['target_id']}'?",
    })
    return {"approved": bool(decision.get("approved", False))}


def route_after_approval(state: HITLState) -> Literal["execute_node", "cancel_node"]:
    return "execute_node" if state.get("approved") else "cancel_node"


async def execute_node(state: HITLState) -> dict:
    """Run the sensitive action only after explicit human sign-off."""
    # Place actual DB delete / email send / webhook call here
    return {"status": f"EXECUTED: {state['action']} on {state['target_id']}"}


async def cancel_node(state: HITLState) -> dict:
    """Abort safely when rejected by the reviewer."""
    return {"status": f"CANCELLED: {state['action']} on {state['target_id']}"}


def build_hitl_graph():
    builder = StateGraph(HITLState)

    builder.add_node("propose", propose_action_node)
    builder.add_node("approval", approval_node)
    builder.add_node("execute_node", execute_node)
    builder.add_node("cancel_node", cancel_node)

    builder.add_edge(START, "propose")
    builder.add_edge("propose", "approval")
    builder.add_conditional_edges(
        "approval",
        route_after_approval,
        {"execute_node": "execute_node", "cancel_node": "cancel_node"},
    )
    builder.add_edge("execute_node", END)
    builder.add_edge("cancel_node", END)

    return builder.compile(checkpointer=InMemorySaver())


hitl_graph = build_hitl_graph()