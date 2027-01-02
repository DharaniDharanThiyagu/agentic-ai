import json
import uuid
import logging
from sqlalchemy.exc import SQLAlchemyError
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from app.agents.supervisor_graph import supervisor_graph
from app.db.session import AsyncSessionLocal
from app.api.dependencies import resolve_principal, require_department
from app.db.models import Conversation

router = APIRouter(tags=["WebSocket Chat"])
logger = logging.getLogger(__name__)


@router.websocket("/ws/chat")
async def websocket_chat(websocket: WebSocket) -> None:
    token = websocket.query_params.get("access_token")
    if not token:
        await websocket.close(code=1008)
        return

    async with AsyncSessionLocal() as db:
        try:
            principal = await resolve_principal(token, db)
        except HTTPException:
            await websocket.close(code=1008)
            return

    department_id = principal.user.department_id
    is_admin = principal.is_admin
    roles = principal.roles

    await websocket.accept()
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "detail": "Invalid JSON"})
                continue
            if not isinstance(payload, dict):
                await websocket.send_json({"type": "error", "detail": "Invalid message"})
                continue

            question = str(payload.get("message", "")).strip()
            conversation_id = payload.get("conversation_id")
            thread_id = conversation_id or str(uuid.uuid4())

            if not question:
                await websocket.send_json({"type": "error", "detail": "Empty message"})
                continue

            async with AsyncSessionLocal() as db:
                if conversation_id:
                    try:
                        conversation_uuid = uuid.UUID(str(conversation_id))
                    except (TypeError, ValueError):
                        await websocket.send_json({
                            "type": "error",
                            "detail": "Invalid conversation ID",
                        })
                        continue
                    conversation = await db.get(Conversation, conversation_uuid)
                    if not conversation:
                        await websocket.send_json({
                            "type": "error",
                            "detail": "Conversation not found",
                        })
                        continue
                    try:
                        require_department(conversation.department_id, principal)
                    except HTTPException as exc:
                        await websocket.send_json({
                            "type": "error",
                            "detail": exc.detail,
                        })
                        continue

            await websocket.send_json({"type": "start", "conversation_id": thread_id})

            async with AsyncSessionLocal() as db:
                final_state: dict = {}
                try:
                    async for event in supervisor_graph.astream(
                        {"question": question, "agent_trace": []},
                        config={"configurable": {
                            "thread_id": thread_id,
                            "db": db,
                            "department_id": department_id,
                            "is_admin": is_admin,
                            "roles": roles,
                            "user_id": str(principal.user.id),
                        }},
                        stream_mode="updates",
                    ):
                        for node_name, update in event.items():
                            final_state.update(update)
                            await websocket.send_json({
                                "type": "agent_step",
                                "node": node_name,
                            })

                    await db.commit()
                except WebSocketDisconnect:
                    await db.commit()
                    raise
                except SQLAlchemyError:
                    await db.rollback()
                    logger.exception("WebSocket database transaction failed")
                    await websocket.send_json({
                        "type": "error",
                        "detail": "Database unavailable",
                    })
                    continue
                except Exception:
                    await db.rollback()
                    logger.exception("WebSocket chat generation failed")
                    await websocket.send_json({
                        "type": "error",
                        "detail": "Chat generation failed",
                    })
                    continue

                await websocket.send_json({
                    "type": "final",
                    "conversation_id": thread_id,
                    "reply": final_state.get("draft_reply", ""),
                    "agent_used": " -> ".join(final_state.get("agent_trace", [])),
                    "citations": [
                        c.model_dump(mode="json")
                        for c in final_state.get("citations", [])
                    ],
                })
    except WebSocketDisconnect:
        print("[ws] Client disconnected cleanly")