"""Review UI for draft semantic-layer entries. approve()/decline() here are
the ONLY paths that move an entry into the live semantic_layer/*.yaml files
that chat sessions read from — this is the trust gate, same one
scripts/review_draft.py uses on the terminal.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from semantic_layer import write

router = APIRouter(prefix="/semantic-layer", tags=["semantic-layer"])


class PendingResponse(BaseModel):
    pending: dict[str, dict[str, dict]]


@router.get("/draft", response_model=PendingResponse)
async def get_pending() -> PendingResponse:
    return PendingResponse(pending=write.list_pending())


class DraftKeyRequest(BaseModel):
    category: str
    key: str


@router.post("/draft/approve")
async def approve_draft(body: DraftKeyRequest) -> dict:
    try:
        write.approve(body.category, body.key)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "approved"}


@router.post("/draft/decline")
async def decline_draft(body: DraftKeyRequest) -> dict:
    try:
        write.decline(body.category, body.key)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "declined"}
