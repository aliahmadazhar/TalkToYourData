"""Chat session endpoints. No chat-message persistence here by design —
history lives entirely in the Managed Agents session.
"""

import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from backend.app import managed_agents

router = APIRouter(prefix="/chat", tags=["chat"])


class CreateSessionResponse(BaseModel):
    session_id: str


class SendMessageRequest(BaseModel):
    text: str


@router.post("/sessions", response_model=CreateSessionResponse)
async def create_session() -> CreateSessionResponse:
    session_id = await managed_agents.create_chat_session()
    return CreateSessionResponse(session_id=session_id)


@router.post("/sessions/{session_id}/messages")
async def send_message(session_id: str, body: SendMessageRequest) -> dict:
    if managed_agents.get_queue(session_id) is None:
        raise HTTPException(status_code=404, detail="Unknown session_id — create one first")
    await managed_agents.send_message(session_id, body.text)
    return {"status": "sent"}


@router.get("/sessions/{session_id}/stream")
async def stream_session(session_id: str) -> StreamingResponse:
    """Generic session event stream — used for both chat and profiling
    sessions, since both are just Managed Agents sessions under the hood.
    """
    queue = managed_agents.get_queue(session_id)
    if queue is None:
        raise HTTPException(status_code=404, detail="Unknown session_id — create one first")

    async def event_generator():
        while True:
            event = await queue.get()
            yield f"data: {json.dumps(event)}\n\n"
            if event.get("type") == "backend.stream_closed":
                break

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
