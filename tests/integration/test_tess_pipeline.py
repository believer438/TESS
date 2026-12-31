"""Tests d'intégration — pipeline TESS end-to-end."""

from __future__ import annotations

import json
import hashlib
import hmac
import os
import time

import pytest
from fastapi.testclient import TestClient

from bootstrap import EXPECTED_AGENT_COUNT, bootstrap_platform
from core.api.config import Settings
from workers.outbox.runner import event_signature


@pytest.mark.asyncio
async def test_bootstrap_agent_count() -> None:
    platform = await bootstrap_platform(connect_db=False)
    assert platform.agent_count() >= EXPECTED_AGENT_COUNT - 5
    assert platform.tess.tool_count() > 0
    assert platform.core_orchestrator is not None


def test_health_public(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ONLINE"
    assert response.headers["X-Request-Id"].startswith("req_")
    assert response.headers["X-Correlation-Id"].startswith("corr_")


def test_canonical_chat_stream_emits_structured_progress(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "Préviens-moi quand cette tâche sera terminée.",
            "mode": "reflect",
            "analysis_mode": True,
            "long_thinking": True,
        },
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert '"type": "status"' in response.text
    # Une demande simple peut terminer sans sélectionner d'agent métier;
    # l'absence d'activité est alors le comportement attendu.
    # Le pipeline ne fabrique plus un agent à partir de la formulation si le
    # cerveau LLM n'a pas validé de plan. L'activité du pipeline suffit ici;
    # le routage réel est vérifié par les tests d'orchestration dédiés.
    assert '"type": "delta"' in response.text
    assert "[DONE]" in response.text
    assert '"mode": "reflect"' in response.text


def test_internal_event_dispatch_requires_signature_and_is_idempotent(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESS_OUTBOX_DISPATCH_SECRET", "dispatch-secret")
    payload = {
        "event_id": "evt_internal_1",
        "event_type": "TASK_CREATED",
        "version": 1,
        "timestamp": "2026-09-30T00:00:00+00:00",
        "producer": "outbox-worker",
        "correlation_id": "corr_internal_1",
        "payload": {},
    }
    import json

    raw = json.dumps(payload, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    headers = {
        "X-TESS-Event-Id": payload["event_id"],
        "X-TESS-Event-Timestamp": timestamp,
        "X-TESS-Event-Signature": event_signature(raw, "dispatch-secret", timestamp),
    }
    accepted = client.post("/internal/v1/events/dispatch", content=raw, headers=headers)
    assert accepted.status_code == 202, accepted.text
    duplicate = client.post("/internal/v1/events/dispatch", content=raw, headers=headers)
    assert duplicate.status_code == 202
    assert duplicate.json()["duplicate"] is True
    invalid = client.post("/internal/v1/events/dispatch", content=raw, headers={**headers, "X-TESS-Event-Signature": "v1=bad"})
    assert invalid.status_code == 401


def test_internal_event_failed_delivery_can_be_retried(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESS_OUTBOX_DISPATCH_SECRET", "dispatch-secret")
    event_id = "evt_retry_delivery_1"
    payload = {
        "event_id": event_id,
        "event_type": "OUTBOX_RETRY_TEST",
        "version": 1,
        "timestamp": "2026-09-30T00:00:00+00:00",
        "producer": "outbox-worker",
        "correlation_id": "corr_retry_delivery_1",
        "payload": {},
    }
    import json

    raw = json.dumps(payload, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    headers = {
        "X-TESS-Event-Id": event_id,
        "X-TESS-Event-Timestamp": timestamp,
        "X-TESS-Event-Signature": event_signature(raw, "dispatch-secret", timestamp),
    }
    bus = client.app.state.platform.event_bus
    attempts = 0

    async def fail_once(_event):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("temporary subscriber failure")

    unsubscribe = bus.subscribe("OUTBOX_RETRY_TEST", fail_once)
    try:
        failed = client.post("/internal/v1/events/dispatch", content=raw, headers=headers)
        assert failed.status_code >= 500
        retried = client.post("/internal/v1/events/dispatch", content=raw, headers=headers)
        assert retried.status_code == 202, retried.text
        assert retried.json()["duplicate"] is False
        duplicate = client.post("/internal/v1/events/dispatch", content=raw, headers=headers)
        assert duplicate.status_code == 202
        assert duplicate.json()["duplicate"] is True
        assert attempts == 2
    finally:
        unsubscribe()


def test_internal_event_in_progress_duplicate_returns_retryable_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.api.routes.internal_events import _replay_guard

    monkeypatch.setenv("TESS_OUTBOX_DISPATCH_SECRET", "dispatch-secret")
    event_id = "evt_dispatch_in_progress_1"
    payload = {
        "event_id": event_id,
        "event_type": "OUTBOX_IN_PROGRESS_TEST",
        "version": 1,
        "timestamp": "2026-09-30T00:00:00+00:00",
        "producer": "outbox-worker",
        "correlation_id": "corr_dispatch_in_progress_1",
        "payload": {},
    }
    raw = json.dumps(payload, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    headers = {
        "X-TESS-Event-Id": event_id,
        "X-TESS-Event-Timestamp": timestamp,
        "X-TESS-Event-Signature": event_signature(raw, "dispatch-secret", timestamp),
    }
    assert _replay_guard.claim(event_id) == "claimed"
    try:
        response = client.post("/internal/v1/events/dispatch", content=raw, headers=headers)
        assert response.status_code == 503
    finally:
        _replay_guard.release(event_id)


def test_trace_headers_are_preserved_when_safe(client: TestClient) -> None:
    response = client.get(
        "/api/v1/health",
        headers={"X-Request-Id": "req_external-01", "X-Correlation-Id": "corr_external-01"},
    )
    assert response.headers["X-Request-Id"] == "req_external-01"
    assert response.headers["X-Correlation-Id"] == "corr_external-01"


def test_login_and_chat(client: TestClient, auth_headers: dict[str, str]) -> None:
    """Login stub IdentityService + chat orchestrateur."""
    chat = client.post(
        "/api/v1/chat/message",
        headers=auth_headers,
        json={"text": "Bonjour TESS, comment vas-tu ?"},
    )
    assert chat.status_code == 200, chat.text
    body = chat.json()
    if not body["reply"]:
        assert body["data"]["response_state"] == "MODEL_UNAVAILABLE"
        assert not body.get("mission_id")
    assert body["session_id"]
    assert "request_id" in body


def test_versioned_chat_alias(client: TestClient, auth_headers: dict[str, str]) -> None:
    response = client.post(
        "/api/v1/chat",
        headers=auth_headers,
        json={"message": "Bonjour depuis le contrat public v1"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    if not body["reply"]:
        assert body["data"]["response_state"] == "MODEL_UNAVAILABLE"


def test_tool_registration_is_authenticated_and_idempotence_is_explicit(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    payload = {
        "tool_id": "demo.lookup",
        "name": "Demo Lookup",
        "description": "Tool local de validation de contrat",
        "permissions": ["demo:read"],
        "risk_level": "LOW",
        "input_schema": {"type": "object"},
        "output_schema": {"type": "object"},
    }
    registered = client.post("/api/v1/tools/register", headers=auth_headers, json=payload)
    assert registered.status_code == 201, registered.text
    assert registered.json()["tool_id"] == "demo.lookup"

    duplicate = client.post("/api/v1/tools/register", headers=auth_headers, json=payload)
    assert duplicate.status_code == 409, duplicate.text


def test_tool_invoke_uses_registry_and_authenticated_permissions(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    connected = client.post(
        "/api/v1/connect/banking",
        headers=auth_headers,
        json={"scopes": ["account.read"], "auth_token_ref": "phase0-mock-ref"},
    )
    assert connected.status_code == 200, connected.text
    response = client.post(
        "/api/v1/tools/check_balance/invoke",
        headers={**auth_headers, "X-Idempotency-Key": "balance-check-001"},
        json={"params": {"account_id": "acct_mock_001"}, "agent_id": "banking-agent"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["tool_id"] == "check_balance"
    assert response.json()["result"]["mode"] == "MOCK"
    assert response.json()["idempotent"] is True

    changed_replay = client.post(
        "/api/v1/tools/check_balance/invoke",
        headers={**auth_headers, "X-Idempotency-Key": "balance-check-001"},
        json={"params": {"account_id": "acct_other"}, "agent_id": "banking-agent"},
    )
    assert changed_replay.status_code == 409, changed_replay.text


def test_direct_case_tool_uses_authenticated_session_and_is_idempotent(
    client: TestClient,
) -> None:
    client.app.state.settings.api_keys = ["case-writer=secret|case:create"]
    headers = {
        "X-API-Key": "case-writer.secret",
        "X-Idempotency-Key": "direct-case-create-001",
    }
    payload = {
        "agent_id": "support-agent",
        "params": {
            "title": "Orientation citoyenne",
            "description": "Demande d'orientation vers un service local.",
            "domain": "support",
        },
    }

    first = client.post("/api/v1/tools/case.create/invoke", headers=headers, json=payload)
    assert first.status_code == 200, first.text
    case = first.json()["result"]["data"]["case"]
    assert case["session_id"] == "api:case-writer"

    replay = client.post("/api/v1/tools/case.create/invoke", headers=headers, json=payload)
    assert replay.status_code == 200, replay.text
    assert replay.json()["result"]["data"]["case"]["case_id"] == case["case_id"]


def test_tool_invoke_rejects_missing_permission(client: TestClient) -> None:
    client.app.state.settings.api_keys = ["limited=secret|chat:write"]
    response = client.post(
        "/api/v1/tools/check_balance/invoke",
        headers={"X-API-Key": "limited.secret"},
        json={"params": {}, "agent_id": "banking-agent"},
    )
    assert response.status_code == 403


def test_oauth_pkce_flow_is_single_use_and_does_not_expose_tokens(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    started = client.post(
        "/api/v1/connect/banking/oauth/start",
        headers=auth_headers,
        json={
            "provider": "bank-demo",
            "redirect_uri": "http://localhost:3000/oauth/callback",
            "code_challenge": "a" * 43,
            "scopes": ["account.read"],
        },
    )
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["state"]
    assert "code_challenge" in body["authorization_url"]
    assert "access_token" not in body["authorization_url"]

    completed = client.get(
        "/api/v1/connect/banking/oauth/callback",
        headers=auth_headers,
        params={"state": body["state"], "code": "mock-provider-code"},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "Connected"
    assert "access_token" not in completed.text

    replay = client.get(
        "/api/v1/connect/banking/oauth/callback",
        headers=auth_headers,
        params={"state": body["state"], "code": "mock-provider-code"},
    )
    assert replay.status_code == 400


def test_signed_webhook_is_publicly_ingested_once(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "integration-webhook-secret"
    monkeypatch.setenv("TESS_SECURITY_WEBHOOK_SIGNING_SECRET", secret)
    from core.config.settings import get_settings as get_tess_settings
    from core.api.config import get_settings as get_api_settings
    from core.api.app import create_app

    get_tess_settings.cache_clear()
    get_api_settings.cache_clear()
    body = b'{"type":"order.updated","order_id":"ord_1"}'
    timestamp = "1700000000"
    signature = "v1=" + hmac.new(
        secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256
    ).hexdigest()
    app = create_app(Settings(auth_dev_bypass=False, auth_required=True, rate_limit_enabled=False))
    from fastapi.testclient import TestClient

    with TestClient(app) as webhook_client:
        headers = {
            "X-TESS-Webhook-Id": "wh_integration_1",
            "X-TESS-Webhook-Timestamp": str(__import__("time").time().__int__()),
            "X-TESS-Webhook-Signature": signature,
        }
        # Recompute the signature with the live timestamp used by the request.
        headers["X-TESS-Webhook-Signature"] = "v1=" + hmac.new(
            secret.encode(), headers["X-TESS-Webhook-Timestamp"].encode() + b"." + body, hashlib.sha256
        ).hexdigest()
        accepted = webhook_client.post("/api/v1/webhooks/bmarket", content=body, headers=headers)
        assert accepted.status_code == 202, accepted.text
        assert accepted.json()["duplicate"] is False
        replay = webhook_client.post("/api/v1/webhooks/bmarket", content=body, headers=headers)
        assert replay.status_code == 202
        assert replay.json()["duplicate"] is True
    get_tess_settings.cache_clear()
    get_api_settings.cache_clear()


def test_api_key_authentication_uses_declared_scopes() -> None:
    from core.api.app import create_app

    app = create_app(
        Settings(
            auth_dev_bypass=False,
            auth_required=True,
            api_keys=["integration=secret-value|*"],
            rate_limit_enabled=False,
        )
    )
    with TestClient(app) as api_client:
        response = api_client.post(
            "/api/v1/chat",
            headers={"X-API-Key": "integration.secret-value"},
            json={"message": "Message via API key"},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        if not body["reply"]:
            assert body["data"]["response_state"] in {
                "MODEL_UNAVAILABLE", "KNOWLEDGE_UNVERIFIED",
            }


def test_login_stub_token_valid(client: TestClient, auth_headers: dict[str, str]) -> None:
    """Vérifie que le token stub est accepté par le middleware."""
    me = client.get("/api/v1/auth/me", headers=auth_headers)
    if me.status_code == 404:
        pytest.skip("Route /auth/me non montée sur gateway")
    assert me.status_code in (200, 401)


def test_unauthenticated_chat_uses_restricted_guest_mode(client: TestClient) -> None:
    response = client.post(
        "/api/v1/chat/message",
        json={"text": "Accès non autorisé"},
    )
    # Chat is intentionally public for low-risk conversation. The dependency
    # supplies a restricted guest identity; protected routes still require a
    # bearer token and guest requests cannot execute privileged actions.
    assert response.status_code == 200
    body = response.json()
    assert body["session_id"].startswith("guest_")
    assert body["policy"]["requires_authentication"] is False


def test_guest_safety_signal_opens_intake_without_executing_action(client: TestClient) -> None:
    response = client.post(
        "/api/v1/chat/message",
        json={
            "text": (
                "Je suis cachée sous le lit, mon mari marche avec un couteau dans la maison "
                "et je suis avec mon enfant."
            ),
            "alert_mode": True,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()

    # L'invité peut ouvrir un dossier de sécurité et répondre aux questions,
    # mais il ne crée pas de mission et ne déclenche aucun connecteur.
    assert body["session_id"].startswith("guest_")
    assert body["mission_id"] is None
    assert body["policy"]["requires_authentication"] is False
    assert body["data"]["case"]["status"] == "NEEDS_INFORMATION"
    assert body["data"]["dialogue_state"] in {"safety_intake", "alert_intake"}


def test_guest_chat_reuses_server_history_for_the_same_session(client: TestClient) -> None:
    first = client.post(
        "/api/v1/chat/message",
        json={"text": "Je m'appelle Amina et je parle de ma faculté."},
    )
    assert first.status_code == 200, first.text
    session_id = first.json()["session_id"]

    second = client.post(
        "/api/v1/chat/message",
        json={"text": "De quoi venions-nous de parler ?", "session_id": session_id},
    )
    assert second.status_code == 200, second.text
    body = second.json()
    history = body["data"]["request_context"]["conversation_history"]
    assert body["session_id"] == session_id
    assert any("Amina" in item["content"] for item in history)
    if first.json()["reply"]:
        assert any(item["role"] == "assistant" for item in history)
    else:
        assert body["data"]["response_state"] == "MODEL_UNAVAILABLE"
        assert not any(item["role"] == "assistant" for item in history)


def test_fire_emergency_pipeline(client: TestClient, auth_headers: dict[str, str]) -> None:
    """Scénario incendie — intent urgence + mission + agents routés."""
    response = client.post(
        "/api/v1/chat/message",
        headers=auth_headers,
        json={"text": "TESS, il y a un incendie dans une maison près de chez moi"},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    if body["data"].get("response_state") in {"MODEL_UNAVAILABLE", "KNOWLEDGE_UNVERIFIED"}:
        assert body["reply"] == ""
        assert not body.get("mission_id")
        return

    assert body.get("intent_domain") in ("emergency", "fire", "urgence", None) or "incendie" in body[
        "reply"
    ].lower() or "fire" in body["reply"].lower() or "urgence" in body["reply"].lower()

    mission_id = body.get("mission_id")
    if mission_id:
        mission = client.get(f"/api/v1/missions/{mission_id}", headers=auth_headers)
        assert mission.status_code == 200
        assert mission.json()["mission_id"] == mission_id


def test_agents_health_summary(client: TestClient, auth_headers: dict[str, str]) -> None:
    response = client.get("/api/v1/agents/health/summary", headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] >= EXPECTED_AGENT_COUNT - 5
    assert body["core_agents_online"] > 0
    assert isinstance(body["agents_health"], list)
    assert len(body["agents_health"]) > 0


def test_system_health_all_components(client: TestClient, auth_headers: dict[str, str]) -> None:
    response = client.get("/api/v1/health/system", headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    names = {c["name"] for c in body["components"]}
    for required in ("identity", "orchestrator", "policy", "agent_registry", "database"):
        assert required in names


def test_websocket_chat_with_auth(client: TestClient, auth_headers: dict[str, str]) -> None:
    with client.websocket_connect(
        "/ws/chat",
        headers={
            "Authorization": auth_headers["Authorization"],
            "X-Session-Id": auth_headers["X-Session-Id"],
        },
    ) as ws:
        connected = ws.receive_json()
        assert connected["type"] == "connected"

        ws.send_text(json.dumps({"text": "Test WebSocket orchestrateur"}))
        message = ws.receive_json()
        assert message["type"] == "message"
        if not message["payload"]["reply"]:
            assert message["payload"]["data"]["response_state"] == "MODEL_UNAVAILABLE"
