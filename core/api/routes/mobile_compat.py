"""Alias routes pour compatibilité app mobile Expo (chemins legacy)."""

from fastapi import APIRouter, Request

from core.api.dependencies import ChatUserDep, UserDep, get_trace_context
from core.api.routes.chat import send_message
from core.api.routes.connect import list_connected_accounts
from core.api.routes.marketplace import _load_marketplace_items
from core.api.schemas import ChatMessageRequest

router = APIRouter()


@router.post("/chat")
async def chat_legacy_alias(
    body: dict,
    user: ChatUserDep,
    request: Request,
) -> dict:
    """Accepte `{message}` au lieu de `{text}` — délègue à /chat/message."""
    text = body.get("message") or body.get("text") or ""
    req = ChatMessageRequest(text=text, session_id=body.get("session_id"))
    trace_ctx = get_trace_context(
        x_request_id=request.headers.get("X-Request-Id"),
        x_correlation_id=request.headers.get("X-Correlation-Id"),
    )
    result = await send_message(req, user, trace_ctx, request)
    return {"reply": result.reply, "session_id": result.session_id}


@router.get("/integrations")
async def integrations_alias(user: UserDep, request: Request) -> dict:
    """Alias legacy `/integrations` → `/connect`."""
    accounts = await list_connected_accounts(user, request)
    return {
        "services": [
            {
                "id": a.account_id,
                "name": a.label,
                "category": a.provider,
                "status": a.status.lower(),
            }
            for a in accounts
        ]
    }


@router.get("/identity/me")
async def identity_me_alias(user: UserDep, request: Request) -> dict:
    """Alias legacy `/identity/me` → profil utilisateur."""
    authorization = request.headers.get("Authorization", "")
    access_token = (
        authorization[7:].strip()
        if authorization.startswith("Bearer ")
        else None
    )
    profile = await request.app.state.tess.identity.get_user(
        user.user_id,
        access_token=access_token,
    )
    return {
        "id": user.user_id,
        "displayName": profile.get("display_name") or profile.get("email", "").split("@")[0],
        "email": profile.get("email", ""),
        "tessId": user.user_id,
        "plan": "citizen",
        "verified": profile.get("email_verified", False),
    }


@router.get("/marketplace/skills")
async def marketplace_skills_alias(request: Request, user: UserDep) -> dict:
    """Liste skills format mobile `{skills: [...]}`."""
    items = _load_marketplace_items(request)
    skills = [i for i in items if i.type == "skill"]
    return {
        "skills": [
            {
                "id": s.id,
                "name": s.name,
                "domain": s.domain or "general",
                "description": s.description,
                "status": "available" if s.status == "AVAILABLE" else "planned",
            }
            for s in skills
        ]
    }


@router.post("/marketplace/skills/{skill_id}/install")
async def install_skill_stub(skill_id: str, _user: UserDep) -> dict:
    """Stub Phase 0 — installation skill marketplace."""
    return {"ok": True, "skill_id": skill_id, "status": "installed"}
