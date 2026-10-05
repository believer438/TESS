"""API versionnée de l'historique conversationnel TESS."""

from fastapi import APIRouter, HTTPException, Query, Request, status

from core.api.dependencies import UserDep
from core.conversations.service import ConversationMessage, ConversationSummary

router = APIRouter()


def _service(request: Request):
    service = getattr(request.app.state.tess, "conversations", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Historique conversationnel indisponible")
    return service


@router.get("", response_model=list[ConversationSummary])
async def list_conversations(
    request: Request,
    user: UserDep,
    search: str = Query(default="", max_length=200),
) -> list[ConversationSummary]:
    return await _service(request).list_for_user(user.user_id, search)


@router.get("/{conversation_id}/messages", response_model=list[ConversationMessage])
async def list_conversation_messages(
    conversation_id: str, request: Request, user: UserDep
) -> list[ConversationMessage]:
    try:
        messages = await _service(request).messages_for_user(user.user_id, conversation_id)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Conversation inaccessible") from exc
    if messages is None:
        raise HTTPException(status_code=404, detail="Conversation introuvable")
    return messages


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str, request: Request, user: UserDep) -> None:
    try:
        deleted = await _service(request).delete(user.user_id, conversation_id)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Conversation inaccessible") from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation introuvable")
