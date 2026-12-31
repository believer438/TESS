from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient


def test_chat_history_is_available_through_canonical_api(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    session_id = "sess_api_conversation_contract"
    headers = {**auth_headers, "X-Session-Id": session_id}
    response = client.post(
        "/api/v1/chat",
        headers=headers,
        json={"message": "Vérifie la conservation de cet échange", "session_id": session_id},
    )
    assert response.status_code == 200, response.text

    conversations = client.get("/api/v1/conversations", headers=headers)
    assert conversations.status_code == 200, conversations.text
    assert any(item["id"] == session_id for item in conversations.json())

    messages = client.get(f"/api/v1/conversations/{session_id}/messages", headers=headers)
    assert messages.status_code == 200, messages.text
    roles = [item["role"] for item in messages.json()]
    if response.json()["reply"]:
        assert roles == ["user", "assistant"]
    else:
        assert roles == ["user"]
        assert response.json()["data"]["response_state"] == "MODEL_UNAVAILABLE"

    other_token = asyncio.run(client.app.state.tess.identity.login("other@tess.local", "other-pass"))
    other_user = {"Authorization": f"Bearer {other_token.access_token}", "X-Session-Id": "sess_other"}
    forbidden = client.get(f"/api/v1/conversations/{session_id}/messages", headers=other_user)
    assert forbidden.status_code == 403

    deleted = client.delete(f"/api/v1/conversations/{session_id}", headers=headers)
    assert deleted.status_code == 204
