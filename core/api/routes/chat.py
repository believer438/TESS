"""Routes de conversation — frontière unique vers l'orchestrateur."""

from __future__ import annotations

from fastapi import APIRouter, Request

from core.api.dependencies import TraceDep, UserDep
from core.api.schemas import ChatMessageRequest, ChatMessageResponse, ChatRequest
from core.security.input_safety import detect_prompt_injection, sanitize_untrusted_text
from fastapi import HTTPException

router = APIRouter()


async def _process_message(
    body: ChatMessageRequest,
    user: UserDep,
    trace: TraceDep,
    request: Request,
) -> ChatMessageResponse:
    try:
        text = sanitize_untrusted_text(body.text)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if detect_prompt_injection(text):
        raise HTTPException(status_code=400, detail="Tentative de contournement des politiques détectée")
    session_id = body.session_id or user.session_id
    resolved_user = user.model_copy(update={"session_id": session_id})
    return await request.app.state.tess.orchestrator.process_message(
        text,
        resolved_user,
        trace,
        authorization=request.headers.get("Authorization"),
    )


@router.post("/message", response_model=ChatMessageResponse)
async def send_message(
    body: ChatMessageRequest,
    user: UserDep,
    trace: TraceDep,
    request: Request,
) -> ChatMessageResponse:
    return await _process_message(body, user, trace, request)


@router.post("", response_model=ChatMessageResponse)
async def create_chat_message(
    body: ChatRequest,
    user: UserDep,
    trace: TraceDep,
    request: Request,
) -> ChatMessageResponse:
    return await _process_message(
        ChatMessageRequest(text=body.message, session_id=body.session_id),
        user,
        trace,
        request,
    )
