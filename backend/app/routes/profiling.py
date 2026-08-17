"""Trigger and stream a NetSuite profiling run from the UI. The run itself
streams over the same generic session-events endpoint as chat
(GET /api/chat/sessions/{id}/stream) — a profiling session is just a
Managed Agents session with extra tools granted, nothing about the stream
plumbing differs.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.app import managed_agents

router = APIRouter(prefix="/profiling", tags=["profiling"])


class StartRunResponse(BaseModel):
    session_id: str


@router.post("/runs", response_model=StartRunResponse)
async def start_profiling_run() -> StartRunResponse:
    netsuite_mcp_url = await managed_agents.get_netsuite_mcp_url()
    if netsuite_mcp_url is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "NetSuite isn't connected yet — connect it on the "
                "Connections tab first. Profiling needs the NetSuite MCP "
                "tools to do real discovery."
            ),
        )
    session_id = await managed_agents.create_profiling_session(netsuite_mcp_url)
    return StartRunResponse(session_id=session_id)
