from types import SimpleNamespace

import pytest
from starlette.websockets import WebSocketDisconnect

from core.api.schemas import ChatMessageResponse, UserContext
from core.types.common import PolicyDecision
from core.api.websocket import chat as websocket_chat_module


class FakeWebSocket:
    def __init__(self) -> None:
        self.headers = {
            "X-Session-Id": "sess_ws_contract",
            "X-User-Id": "user_ws_contract",
        }
        self.app = SimpleNamespace(state=SimpleNamespace(tess=None))
        self.sent: list[dict] = []
        self._received = False

    async def accept(self) -> None:
        return None

    async def send_json(self, value: dict) -> None:
        self.sent.append(value)

    async def receive_text(self) -> str:
        if self._received:
            raise WebSocketDisconnect(code=1000)
        self._received = True
        return '{"message":"bonjour","mode":"assistant","structured_events":true}'

    async def close(self, **_: object) -> None:
        return None


@pytest.mark.asyncio
async def test_websocket_uses_shared_chat_pipeline_and_structured_events(monkeypatch):
    websocket = FakeWebSocket()
    user = UserContext(
        user_id="user_ws_contract",
        session_id="sess_ws_contract",
        roles=frozenset({"user"}),
    )
    captured: dict[str, object] = {}

    async def fake_resolve(_websocket, _session_id, _user_id):
        return user

    async def fake_process(body, resolved_user, trace, request, **callbacks):
        captured["body"] = body
        captured["user"] = resolved_user
        captured["trace"] = trace
        await callbacks["progress_callback"]("UNDERSTAND")
        await callbacks["token_callback"]("Bonjour !")
        return ChatMessageResponse(
            request_id=trace.request_id,
            session_id=body.session_id or "sess_ws_contract",
            reply="Bonjour !",
            policy=PolicyDecision(allowed=True).model_dump(),
        )

    monkeypatch.setattr(websocket_chat_module, "_resolve_ws_user", fake_resolve)
    monkeypatch.setattr(websocket_chat_module, "_process_message", fake_process)

    await websocket_chat_module.websocket_chat(websocket)

    event_types = [event["type"] for event in websocket.sent]
    assert event_types[0] == "connected"
    assert "turn.started" in event_types
    assert "activity" in event_types
    assert "response.delta" in event_types
    assert "message" in event_types
    assert "response.completed" in event_types
    assert event_types[-1] == "turn.completed"
    assert captured["body"].text == "bonjour"
    assert captured["body"].session_id == "sess_ws_contract"
