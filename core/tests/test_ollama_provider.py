from __future__ import annotations

import pytest

from core.config.settings import AISettings
from core.intelligence.providers.ollama_provider import OllamaLLMProvider
from core.intelligence.types import LLMMessage, LLMRole


@pytest.mark.asyncio
async def test_ollama_requests_constrained_json_for_structured_calls(monkeypatch) -> None:
    import httpx

    requests: list[dict] = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "model": "qwen3:0.6b",
                "message": {"content": '{"required_agents":["market-agent"]}'},
                "prompt_eval_count": 12,
                "eval_count": 8,
            }

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args) -> None:
            return None

        async def post(self, url: str, *, json: dict) -> FakeResponse:
            requests.append({"url": url, "payload": json})
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    provider = OllamaLLMProvider(
        AISettings(ai_provider="ollama", ollama_model="qwen3:0.6b")
    )
    response = await provider.complete_json([
        LLMMessage(role=LLMRole.USER, content="Recherche un produit."),
    ])

    assert requests[0]["payload"]["format"] == "json"
    assert response.structured == {"required_agents": ["market-agent"]}


@pytest.mark.asyncio
async def test_ollama_plain_text_call_does_not_force_json(monkeypatch) -> None:
    import httpx

    requests: list[dict] = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"model": "qwen3:0.6b", "message": {"content": "Bonjour."}}

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args) -> None:
            return None

        async def post(self, url: str, *, json: dict) -> FakeResponse:
            requests.append({"url": url, "payload": json})
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    provider = OllamaLLMProvider(
        AISettings(ai_provider="ollama", ollama_model="qwen3:0.6b")
    )
    await provider.complete([
        LLMMessage(role=LLMRole.USER, content="Bonjour."),
    ])

    assert "format" not in requests[0]["payload"]
