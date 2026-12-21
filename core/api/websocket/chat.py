"""WebSocket /ws/chat — conversation temps réel via orchestrateur."""

import json
from uuid import uuid4

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from core.api.config import get_settings
from core.api.routes.chat import _process_message
from core.api.schemas import ChatMessageRequest, TraceContext, UserContext, WebSocketChatEvent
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

    # An optional-auth deployment still treats anonymous WebSocket clients as
    # guests. Phase 0 permissions are reserved for the explicit development
    # bypass and must never be granted merely because authentication is off.
    return UserContext(
        user_id=f"guest_{session_id}",
        session_id=session_id,
        roles=["guest"],
        permissions=[],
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

            text = (data.get("text") or data.get("message") or "").strip()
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
            structured_events = bool(
                data.get("structured_events") is True
                or str(data.get("protocol") or "").casefold() == "v2"
            )

            if structured_events:
                await websocket.send_json(
                    WebSocketChatEvent(
                        type="turn.started",
                        payload={"session_id": session_id, "text_received": True},
                        correlation_id=trace.correlation_id,
                    ).model_dump()
                )

            async def progress(phase: str) -> None:
                if not structured_events:
                    return
                await websocket.send_json(
                    WebSocketChatEvent(
                        type="activity",
                        payload={
                            "activity": {
                                "id": phase.lower(),
                                "stage": phase,
                                "status": "running",
                            }
                        },
                        correlation_id=trace.correlation_id,
                    ).model_dump()
                )

            async def token(content: str) -> None:
                if not structured_events:
                    return
                await websocket.send_json(
                    WebSocketChatEvent(
                        type="response.delta",
                        payload={"delta": content},
                        correlation_id=trace.correlation_id,
                    ).model_dump()
                )

            result = await _process_message(
                ChatMessageRequest(
                    text=text,
                    session_id=session_id,
                    mode=str(data.get("mode") or "assistant"),
                    analysis_mode=bool(data.get("analysis_mode", False)),
                    long_thinking=bool(data.get("long_thinking", False)),
                    alert_mode=bool(data.get("alert_mode", False)),
                    confirmed=bool(data.get("confirmed", False)),
                ),
                user,
                trace,
                websocket,
                progress_callback=progress,
                token_callback=token,
            )

            # ``message`` reste émis pour les clients WebSocket historiques;
            # ``response.completed`` constitue le contrat événementiel
            # structuré utilisé par les nouveaux clients.
            await websocket.send_json(
                WebSocketChatEvent(
                    type="message",
                    payload=result.model_dump(),
                    correlation_id=trace.correlation_id,
                ).model_dump()
            )

            if structured_events:
                await websocket.send_json(
                    WebSocketChatEvent(
                        type="response.completed",
                        payload={"response": result.model_dump()},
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

            if structured_events:
                await websocket.send_json(
                    WebSocketChatEvent(
                        type="turn.completed",
                        payload={"session_id": result.session_id},
                        correlation_id=trace.correlation_id,
                    ).model_dump()
                )

    except WebSocketDisconnect:
        manager.disconnect(session_id)
    finally:
        manager.disconnect(session_id)
