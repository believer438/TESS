"""WebSocket /ws/chat — conversation temps réel via orchestrateur."""

import json
from uuid import uuid4

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from core.api.config import get_settings
from core.api.schemas import TraceContext, UserContext, WebSocketChatEvent
from core.security.defaults import phase0_stub_permissions

router = APIRouter()


class ChatConnectionManager:
    def __init__(self) -> None:
        self.active: dict[str, WebSocket] = {}

    async def connect(self, session_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active[session_id] = websocket

    def disconnect(self, session_id: str) -> None:
        self.active.pop(session_id, None)

    async def send_event(self, session_id: str, event: WebSocketChatEvent) -> None:
        ws = self.active.get(session_id)
        if ws:
            await ws.send_json(event.model_dump())


manager = ChatConnectionManager()


async def _resolve_ws_user(websocket: WebSocket, session_id: str, user_id: str) -> UserContext | None:
    settings = get_settings()
    auth_header = websocket.headers.get("Authorization", "")
    token: str | None = None
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()

    tess = websocket.app.state.tess
    if token:
        user = await tess.identity.validate_token(token)
        if user is not None:
            return user.model_copy(update={"session_id": session_id})

    if settings.auth_dev_bypass:
        return UserContext(
            user_id=user_id,
            session_id=session_id,
            permissions=phase0_stub_permissions(),
        )

    if settings.auth_required:
        return None

    return UserContext(
        user_id=user_id,
        session_id=session_id,
        permissions=phase0_stub_permissions(),
    )


@router.websocket("/chat")
async def websocket_chat(websocket: WebSocket) -> None:
    session_id = websocket.headers.get("X-Session-Id", f"sess_{uuid4().hex[:12]}")
    user_id = websocket.headers.get("X-User-Id", "usr_ws")

    user = await _resolve_ws_user(websocket, session_id, user_id)
    if user is None:
        await websocket.close(code=4401, reason="Authentification requise")
        return

    await manager.connect(session_id, websocket)
    tess = websocket.app.state.tess

    await websocket.send_json(
        WebSocketChatEvent(
            type="connected",
            payload={"session_id": session_id, "message": "Connexion WebSocket établie"},
        ).model_dump()
    )

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                data = {"text": raw}

            text = (data.get("text") or "").strip()
            if not text:
                await websocket.send_json(
                    WebSocketChatEvent(
                        type="error",
                        payload={"message": "Champ 'text' requis"},
                    ).model_dump()
                )
                continue

            trace = TraceContext(
                request_id=f"ws_{uuid4().hex[:12]}",
                correlation_id=data.get("correlation_id", f"corr_{uuid4().hex[:8]}"),
            )

            result = await tess.orchestrator.process_message(text, user, trace)

            await websocket.send_json(
                WebSocketChatEvent(
                    type="message",
                    payload=result.model_dump(),
                    correlation_id=trace.correlation_id,
                ).model_dump()
            )

            if result.requires_confirmation:
                await websocket.send_json(
                    WebSocketChatEvent(
                        type="confirmation_required",
                        payload={
                            "mission_id": result.mission_id,
                            "policy": result.policy,
                        },
                        correlation_id=trace.correlation_id,
                    ).model_dump()
                )

    except WebSocketDisconnect:
        manager.disconnect(session_id)
