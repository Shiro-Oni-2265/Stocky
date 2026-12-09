import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.deps import CurrentUser, get_current_user
from packages.ai_agent.orchestrator import resolve_copilot_approval, run_copilot_turn
from packages.domain.db import get_db
from packages.domain.models import CopilotConversation, CopilotMessage

router = APIRouter(prefix="/copilot", tags=["copilot"])


class CopilotChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None
    locale: Literal["vi", "en"] = "vi"
    provider_override: Literal["none", "ollama", "openai"] | None = None


@router.get("/conversations")
def list_conversations(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(CopilotConversation)
        .where(
            CopilotConversation.organization_id == current_user.organization_id,
            CopilotConversation.user_id == current_user.id,
        )
        .order_by(CopilotConversation.updated_at.desc())
        .limit(30)
    ).all()
    return [
        {
            "id": c.id,
            "title": c.title,
            "created_at": c.created_at.isoformat(),
            "updated_at": c.updated_at.isoformat(),
        }
        for c in rows
    ]


@router.get("/conversations/{conversation_id}/messages")
def get_conversation_messages(
    conversation_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conv = db.get(CopilotConversation, conversation_id)
    if (
        not conv
        or conv.organization_id != current_user.organization_id
        or conv.user_id != current_user.id
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    msgs = db.scalars(
        select(CopilotMessage)
        .where(CopilotMessage.conversation_id == conv.id)
        .order_by(CopilotMessage.created_at.asc())
    ).all()
    return [
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "evidence": m.evidence_json,
            "tool_calls": m.tool_calls_json,
            "pending_approval": m.pending_approval_json,
            "created_at": m.created_at.isoformat(),
        }
        for m in msgs
    ]


@router.post("/chat")
def chat_with_copilot(
    payload: CopilotChatRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return run_copilot_turn(
            db=db,
            user=current_user,
            message=payload.message,
            conversation_id=payload.conversation_id,
            locale=payload.locale,
            provider_override=payload.provider_override,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/chat/stream")
def stream_chat_with_copilot(
    payload: CopilotChatRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        result = run_copilot_turn(
            db=db,
            user=current_user,
            message=payload.message,
            conversation_id=payload.conversation_id,
            locale=payload.locale,
            provider_override=payload.provider_override,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    def _event_stream():
        for tc in result.get("tool_calls", []):
            yield f"event: tool_call\ndata: {json.dumps(tc)}\n\n"
        yield f"event: message\ndata: {json.dumps(result)}\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(_event_stream(), media_type="text/event-stream")


@router.post("/approvals/{execution_id}/approve")
def approve_copilot_action(
    execution_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return resolve_copilot_approval(db, current_user, execution_id, approve=True)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/approvals/{execution_id}/reject")
def reject_copilot_action(
    execution_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return resolve_copilot_approval(db, current_user, execution_id, approve=False)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
