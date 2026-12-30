import json
import uuid
import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app.agents.supervisor_graph import supervisor_graph
from app.db.session import AsyncSessionLocal
from app.core.security import decode_access_token
from app.db.models import User

router = APIRouter(tags=["WebSocket Chat"])


@router.websocket("/ws/chat")
async def websocket_chat(websocket: WebSocket) -> None:
    token = websocket.query_params.get("access_token")
    if not token:
        await websocket.close(code=1008)
        return
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        await websocket.close(code=1008)
        return
    async with AsyncSessionLocal() as db:
        user = await db.get(User, user_id)
        if not user or not user.is_active:
            await websocket.close(code=1008)
            return
    await websocket.accept()
    try:
        while True:
            raw = await websocket.receive_text()
            payload = json.loads(raw)
            question = payload.get("message", "").strip()
            thread_id = payload.get("conversation_id") or str(uuid.uuid4())

            if not question:
                await websocket.send_json({"type": "error", "detail": "Empty message"})
                continue

            await websocket.send_json({"type": "start", "conversation_id": thread_id})

            async with AsyncSessionLocal() as db:
                final_state: dict = {}
                async for event in supervisor_graph.astream(
                    {"question": question, "agent_trace": []},
                    config={"configurable": {"thread_id": thread_id, "db": db}},
                    stream_mode="updates",
                ):
                    for node_name, update in event.items():
                        final_state.update(update)
                        await websocket.send_json({
                            "type": "agent_step",
                            "node": node_name,
                        })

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