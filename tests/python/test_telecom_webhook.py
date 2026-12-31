import hashlib
import hmac
import json
import time
from types import SimpleNamespace

import httpx
import pytest
from starlette.requests import Request

from core.communication.telecom_webhook import TelecomWebhookTool


@pytest.mark.asyncio
async def test_telecom_webhook_requires_provider_acceptance_and_returns_call_reference():
    captured = {}

    async def receive(request: httpx.Request) -> httpx.Response:
        captured["authorization"] = request.headers.get("Authorization")
        captured["idempotency_key"] = request.headers.get("Idempotency-Key")
        captured["payload"] = await request.aread()
        return httpx.Response(202, json={"accepted": True, "call_id": "call-42"})

    transport = httpx.MockTransport(receive)
    handler = TelecomWebhookTool(
        "https://provider.example/actions",
        "private-provider-key",
        client_factory=lambda **kwargs: httpx.AsyncClient(transport=transport, **kwargs),
    )
    result = await handler(
        "user-1",
        {"destination": "+243000000000", "purpose": "transmettre un signalement", "case_id": "case-1"},
        {"correlation_id": "corr-call-1"},
        tool_id="make_call",
    )

    assert result["status"] == "SUCCESS"
    assert result["verified"] is True
    assert result["data"] == {
        "status": "ACCEPTED_BY_PROVIDER",
        "provider_reference": "call-42",
        "operation": "initiate_call",
    }
    assert captured["authorization"] == "Bearer private-provider-key"
    assert captured["idempotency_key"].startswith("tess_telecom_")
    assert b"private-provider-key" not in captured["payload"]


@pytest.mark.asyncio
async def test_unconfigured_or_unverified_telecom_does_not_claim_execution():
    unconfigured = TelecomWebhookTool(None)
    result = await unconfigured(
        "user-1", {"destination": "service local", "purpose": "signalement"}, {},
        tool_id="make_call",
    )
    assert result["status"] == "UNAVAILABLE"
    assert result["verified"] is False
    assert result["data"] == {"status": "NOT_EXECUTED"}

    async def unverified_response(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"call_id": "call-42"})

    transport = httpx.MockTransport(unverified_response)
    configured = TelecomWebhookTool(
        "https://provider.example/actions",
        client_factory=lambda **kwargs: httpx.AsyncClient(transport=transport, **kwargs),
    )
    result = await configured(
        "user-1", {"destination": "service local", "purpose": "signalement"}, {},
        tool_id="make_call",
    )
    assert result["status"] == "OUTCOME_UNKNOWN"
    assert result["verified"] is False
    assert result["data"] == {"status": "OUTCOME_UNKNOWN"}


def test_telecom_webhook_rejects_insecure_production_url():
    with pytest.raises(ValueError, match="HTTPS"):
        TelecomWebhookTool("http://provider.example/actions", production=True)


@pytest.mark.asyncio
async def test_mock_mode_never_calls_a_configured_telecom_endpoint():
    async def must_not_run(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Un webhook ne doit pas être appelé en mode MOCK")

    transport = httpx.MockTransport(must_not_run)
    handler = TelecomWebhookTool(
        "https://provider.example/actions",
        production=False,
        mode="MOCK",
        client_factory=lambda **kwargs: httpx.AsyncClient(transport=transport, **kwargs),
    )
    result = await handler(
        "user-1", {"destination": "service local", "purpose": "signalement"}, {},
        tool_id="make_call",
    )
    assert result["status"] == "UNAVAILABLE"
    assert result["data"] == {"status": "NOT_EXECUTED"}


@pytest.mark.asyncio
async def test_confirmed_call_agent_executes_webhook_once_and_reports_provider_receipt(tmp_path):
    from agents.base.agent import AgentHandleInput
    from agents.canonical.agents import CALL_AGENT, CanonicalAgent
    from bootstrap import bootstrap_platform, shutdown_platform
    from core.cases import CaseService, CaseStatus

    requests = []

    async def provider(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(202, json={"accepted": True, "call_id": "call-accepted-1"})

    transport = httpx.MockTransport(provider)
    handler = TelecomWebhookTool(
        "https://provider.example/actions",
        case_service=None,
        client_factory=lambda **kwargs: httpx.AsyncClient(transport=transport, **kwargs),
    )
    platform = await bootstrap_platform(connect_db=False)
    try:
        case_service = CaseService(path=tmp_path / "call-confirmation.json")
        handler.case_service = case_service
        platform.tool_registry.bind_handler(
            "make_call",
            lambda user_id, params, context: handler(
                user_id, params, context, tool_id="make_call"
            ),
        )
        platform.tool_registry.set_confirmation_consumer(case_service.consume_pending_action)
        agent = CanonicalAgent(
            _definition=CALL_AGENT.definition,
            _tool_registry=platform.tool_registry,
            _event_bus=platform.event_bus,
        )
        action = {
            "capability": "make_call",
            "tool_arguments": {
                "destination": "+243000000000",
                "purpose": "transmettre le signalement",
            },
            "user_id": "call-user",
            "session_id": "call-session",
            "user_permissions": ["communication:call"],
        }
        preview = await agent.handle(AgentHandleInput(
            intent="Appelle le service local",
            mission_id="mission-call",
            correlation_id="corr-call-confirmed",
            context=action,
        ))
        assert preview.status == "WAITING_USER"
        assert preview.output["requires_confirmation"] is True
        case = await case_service.create_or_update(
            user_id="call-user",
            session_id="call-session",
            values={
                "status": CaseStatus.AWAITING_CONFIRMATION,
                "collected": {"pending_action": preview.output["confirmation_binding"]},
            },
        )
        persisted_case = case.model_dump(mode="json")

        confirmed = await agent.handle(AgentHandleInput(
            intent="Appelle le service local",
            mission_id="mission-call",
            correlation_id="corr-call-confirmed",
            context={
                **action,
                "request_context": {"confirmed": True, "pending_case": persisted_case},
            },
        ))
        assert confirmed.status == "COMPLETED", confirmed.output
        assert confirmed.output["result"]["status"] == "SUCCESS"
        assert confirmed.output["result"]["verified"] is True
        assert confirmed.output["provider_state"] == "ACCEPTED_BY_PROVIDER"
        assert "reste à confirmer" in confirmed.message
        assert confirmed.output["result"]["data"]["provider_reference"] == "call-accepted-1"
        assert len(requests) == 1
        saved_after_call = await case_service.get(case.case_id, "call-user")
        assert saved_after_call is not None
        assert saved_after_call.communications == [{
            "tool_id": "make_call",
            "status": "ACCEPTED_BY_PROVIDER",
            "provider_reference": "call-accepted-1",
            "correlation_id": "corr-call-confirmed",
        }]
        assert "+243000000000" not in str(saved_after_call.communications)
        delivered_case = await case_service.record_communication_update(
            case_id=case.case_id,
            provider_reference="call-accepted-1",
            status="COMPLETED",
            external_event_id="provider-event-1",
        )
        replayed_callback = await case_service.record_communication_update(
            case_id=case.case_id,
            provider_reference="call-accepted-1",
            status="COMPLETED",
            external_event_id="provider-event-1",
        )
        assert delivered_case is not None
        assert replayed_callback is not None
        assert len(replayed_callback.communications) == 1
        assert replayed_callback.communications[0]["status"] == "COMPLETED"
        assert replayed_callback.communications[0]["external_event_ids"] == ["provider-event-1"]
        older_status = await case_service.record_communication_update(
            case_id=case.case_id,
            provider_reference="call-accepted-1",
            status="RINGING",
            external_event_id="provider-event-older",
        )
        assert older_status is not None
        assert older_status.communications[0]["status"] == "COMPLETED"
        with pytest.raises(ValueError, match="incompatible"):
            await case_service.record_communication_update(
                case_id=case.case_id,
                provider_reference="call-accepted-1",
                status="DELIVERED",
                external_event_id="provider-event-invalid",
            )

        consumed_case = (await case_service.get(case.case_id, "call-user")).model_dump(mode="json")
        replay = await agent.handle(AgentHandleInput(
            intent="Appelle le service local",
            mission_id="mission-call",
            correlation_id="corr-call-confirmed",
            context={
                **action,
                "request_context": {"confirmed": True, "pending_case": consumed_case},
            },
        ))
        assert replay.status == "WAITING_USER"
        assert replay.output["confirmation_consumed"] is True
        assert len(requests) == 1
    finally:
        await shutdown_platform(platform)


@pytest.mark.asyncio
async def test_signed_telecom_callback_updates_case_once(monkeypatch, tmp_path):
    from fastapi import FastAPI, HTTPException
    from core.api.routes.webhooks import receive_telecom_status_webhook
    from core.cases import CaseService
    from core.config.settings import get_settings
    from core.events.bus import AsyncEventBus
    from core.notifications.service import NotificationService

    secret = "local-test-telecom-hook-secret"
    monkeypatch.setenv("TESS_SECURITY_WEBHOOK_SIGNING_SECRET", secret)
    get_settings.cache_clear()
    bus = AsyncEventBus()
    cases = CaseService(path=tmp_path / "telecom-callback-case.json", event_bus=bus)
    notifications = NotificationService(
        event_bus=bus,
        path=tmp_path / "telecom-callback-notifications.json",
    )
    case = await cases.create_or_update(
        user_id="owner-1",
        session_id="session-1",
        values={
            "communications": [{
                "tool_id": "make_call",
                "status": "ACCEPTED_BY_PROVIDER",
                "provider_reference": "call-callback-1",
                "correlation_id": "corr-callback-1",
            }]
        },
    )
    app = FastAPI()
    app.state.tess = SimpleNamespace(
        orchestrator=SimpleNamespace(case_service=cases)
    )
    body = json.dumps({
        "type": "TESS_TELECOM_STATUS",
        "case_id": case.case_id,
        "provider_reference": "call-callback-1",
        "status": "COMPLETED",
    }, separators=(",", ":")).encode()
    event_id = "telecom-callback-test-event-unique"
    timestamp = str(int(time.time()))
    signature = "v1=" + hmac.new(
        secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256
    ).hexdigest()

    async def send(*, supplied_signature: str = signature):
        consumed = False

        async def receive():
            nonlocal consumed
            if consumed:
                return {"type": "http.request", "body": b"", "more_body": False}
            consumed = True
            return {"type": "http.request", "body": body, "more_body": False}

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/webhooks/telecom/provider-test",
            "headers": [
                (b"x-tess-webhook-id", event_id.encode()),
                (b"x-tess-webhook-timestamp", timestamp.encode()),
                (b"x-tess-webhook-signature", supplied_signature.encode()),
            ],
            "app": app,
        }
        return await receive_telecom_status_webhook("provider-test", Request(scope, receive))

    try:
        with pytest.raises(HTTPException) as invalid:
            await send(supplied_signature="v1=invalid")
        assert invalid.value.status_code == 401

        accepted = await send()
        assert accepted["accepted"] is True
        assert accepted["status"] == "COMPLETED"
        updated = await cases.get(case.case_id, "owner-1")
        assert updated is not None
        assert updated.communications[0]["status"] == "COMPLETED"
        owner_notifications = await notifications.list_for_user("owner-1")
        communication_notice = next(
            item for item in owner_notifications
            if item.kind == "communication"
        )
        assert "appel est terminé" in communication_notice.body
        assert "call-callback-1" not in communication_notice.body
        duplicate = await send()
        assert duplicate["duplicate"] is True
        assert len((await cases.get(case.case_id, "owner-1")).events) == len(updated.events)
    finally:
        notifications.close()
        get_settings.cache_clear()

