import httpx
import pytest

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

    assert result["status"] == "ACCEPTED"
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

