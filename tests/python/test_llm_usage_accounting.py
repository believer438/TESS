"""Budgets configurables et mesures des appels terminés."""

import pytest
import json

from core.config.settings import AISettings
from core.intelligence.providers.llm_gateway import LLMGateway
from core.intelligence.request_budget import request_budget
from core.intelligence.types import LLMMessage, LLMResponse, LLMRole, LLMStreamChunk, LLMUsage
from core.monitoring.metrics_store import MetricsStore


def test_request_limits_can_be_configured(monkeypatch) -> None:
    monkeypatch.setenv("TESS_AI_MAX_CONTEXT_TOKENS", "2048")
    monkeypatch.setenv("TESS_AI_REQUEST_MAX_CALLS", "2")
    settings = AISettings()
    assert settings.ai_max_context_tokens == 2048
    assert settings.ai_request_max_calls == 2


class Provider:
    provider_name = "test"

    async def complete(self, messages, **kwargs):
        return LLMResponse(
            content="ok", model="model", provider="test",
            usage=LLMUsage(prompt_tokens=12, completion_tokens=3, cost_usd=0.02),
        )

    async def stream(self, messages, **kwargs):
        yield LLMStreamChunk(content="ok", model="model", provider="test")
        yield LLMStreamChunk(done=True, model="model", provider="test", usage=LLMUsage(
            prompt_tokens=10, completion_tokens=2,
        ))


@pytest.mark.asyncio
async def test_gateway_tracks_reported_usage_and_unknown_cost() -> None:
    gateway = LLMGateway(Provider())
    messages = [LLMMessage(role=LLMRole.USER, content="bonjour")]
    with request_budget("req") as budget:
        budget.mission_id = "mission"
        await gateway.complete(messages, max_tokens=32)
        assert budget.snapshot()["cost_complete"] is True
        _ = [chunk async for chunk in gateway.stream(messages, max_tokens=32)]
        snapshot = budget.snapshot()

    assert snapshot["mission_id"] == "mission"
    assert snapshot["reported_prompt_tokens"] == 22
    assert snapshot["completion_tokens"] == 5
    assert snapshot["cost_usd"] == 0.02
    assert snapshot["cost_complete"] is False
    assert len(snapshot["calls"]) == 2
    assert snapshot["calls"][1]["cost_usd"] is None
    assert all(call["duration_ms"] >= 0 for call in snapshot["calls"])


@pytest.mark.asyncio
async def test_fallback_stream_records_usage() -> None:
    class Unavailable(Provider):
        async def stream(self, messages, **kwargs):
            raise TimeoutError("unavailable")
            yield

    gateway = LLMGateway(Unavailable(), Provider())
    with request_budget("req") as budget:
        _ = [chunk async for chunk in gateway.stream(
            [LLMMessage(role=LLMRole.USER, content="bonjour")], max_tokens=32,
        )]
        snapshot = budget.snapshot()
    assert snapshot["provider_failures"] == 1
    assert snapshot["reported_prompt_tokens"] == 10
    assert snapshot["completion_tokens"] == 2
    assert not snapshot["cost_complete"]


@pytest.mark.asyncio
async def test_metrics_show_incomplete_costs() -> None:
    store = MetricsStore()
    await store.record_llm_request({
        "request_id": "r", "mission_id": "m", "correlation_id": "c",
        "model_calls": 1, "input_tokens": 15, "reported_input_tokens": 12,
        "estimated_cost": 0.0, "cost_complete": False,
    })
    summary = await store.llm_summary()
    assert summary["unpriced_requests"] == 1
    assert summary["reported_prompt_tokens"] == 12
    assert summary["recent"][0]["mission_id"] == "m"


@pytest.mark.asyncio
async def test_gateway_reports_irreducible_context_without_calling_provider() -> None:
    class NeverCalled(Provider):
        async def complete(self, messages, **kwargs):
            pytest.fail("Le fournisseur ne doit pas être appelé")

    gateway = LLMGateway(NeverCalled())
    with request_budget("req", max_provider_tokens=100) as budget:
        response = await gateway.complete([
            LLMMessage(role=LLMRole.SYSTEM, content="contrat " * 200),
            LLMMessage(role=LLMRole.USER, content=json.dumps({"message": "bonjour"})),
        ], max_tokens=20)
        assert response.fallback
        assert response.content == ""
        assert budget.model_calls == 0
        assert gateway.last_metrics.status == "budget_exceeded"


@pytest.mark.asyncio
async def test_gateway_outage_does_not_return_prebuilt_chat_text() -> None:
    class Unavailable:
        provider_name = "unavailable-test"

        async def complete(self, messages, **kwargs):
            raise TimeoutError("provider offline")

        async def stream(self, messages, **kwargs):
            raise TimeoutError("provider offline")
            yield

    response = await LLMGateway(Unavailable()).complete(
        [LLMMessage(role=LLMRole.USER, content="Qui es-tu ?")],
        max_tokens=32,
    )
    assert response.fallback
    assert response.content == ""
