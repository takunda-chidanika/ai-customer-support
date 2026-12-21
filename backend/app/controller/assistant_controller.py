"""The floating staff assistant. Admins and agents."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.ai import staff_assistant
from app.dto.dashboard_dtos import ChatRequest
from app.security.auth import require_role

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/assistant", tags=["assistant"], dependencies=[Depends(require_role("admin", "agent"))])


@router.post("/chat")
def chat(request: ChatRequest) -> dict:
    if request.messages[-1].role != "user":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The last message must be a question")
    try:
        reply = staff_assistant.chat([turn.model_dump() for turn in request.messages])
    except Exception:
        logger.exception("Assistant failed")
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="The assistant is not available right now") from None
    return {"reply": reply}
