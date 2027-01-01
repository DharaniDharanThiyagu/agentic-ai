import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from langgraph.types import Command
from pydantic import BaseModel

from app.agents.hitl_graph import hitl_graph
from app.api.dependencies import Principal, require_login_or_admin_token

router = APIRouter(prefix="/hitl", tags=["Human-in-the-Loop"])


class StartHITLRequest(BaseModel):
    action: str
    target_id: str


class ResumeHITLRequest(BaseModel):
    thread_id: str
    approved: bool


@router.post("/start")
async def start_hitl_action(
    payload: StartHITLRequest,
    principal: Principal | None = Depends(require_login_or_admin_token),
) -> dict:
    if principal is not None:
        if not principal.is_admin and "department_manager" not in principal.roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Approval permission denied",
            )
    thread_id = str(uuid.uuid4())
    result = await hitl_graph.ainvoke(
        {"action": payload.action, "target_id": payload.target_id},
        config={"configurable": {"thread_id": thread_id}},
    )
    interrupts = result.get("__interrupt__", [])
    return {
        "thread_id": thread_id,
        "status": "paused_for_approval" if interrupts else result.get("status"),
        "prompt": interrupts[0].value if interrupts else None,
    }


@router.post("/resume")
async def resume_hitl_action(
    payload: ResumeHITLRequest,
    principal: Principal | None = Depends(require_login_or_admin_token),
) -> dict:
    if principal is not None:
        if not principal.is_admin and "department_manager" not in principal.roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Approval permission denied",
            )
    result = await hitl_graph.ainvoke(
        Command(resume={"approved": payload.approved}),
        config={"configurable": {"thread_id": payload.thread_id}},
    )
    return {
        "thread_id": payload.thread_id,
        "status": result.get("status"),
        "approved": result.get("approved"),
    }