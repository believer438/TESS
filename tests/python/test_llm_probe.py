"""Diagnostic du modèle sans appel réseau dans les tests."""

import pytest

from core.intelligence.types import LLMResponse, LLMUsage
from tools.check_llm import probe


class FakeProvider:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    async def complete_json(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        if self.error:
            raise self.error
        return self.response


@pytest.mark.asyncio
async def test_probe_reports_usage_without_response_content():
    provider = FakeProvider(LLMResponse(content="private response", model="test", provider="fake",
                                        structured={"ready": True}, usage=LLMUsage(total_tokens=12)))
    result = await probe(provider)
    assert result["status"] == "ok"
    assert result["usage"]["total_tokens"] == 12
    assert "private response" not in str(result)
    assert len(provider.calls) == 1
    assert provider.calls[0][1]["max_tokens"] == 48


@pytest.mark.asyncio
async def test_probe_rejects_fallback_and_hides_error_message():
    response = LLMResponse(content="", model="test", provider="fake", structured={"ready": True}, fallback=True)
    assert (await probe(FakeProvider(response)))["status"] == "invalid_response"
    result = await probe(FakeProvider(error=RuntimeError("private error")))
    assert result["status"] == "error"
    assert "private error" not in str(result)
