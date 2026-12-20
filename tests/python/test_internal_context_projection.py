"""Le second passage reçoit uniquement les résultats demandés et bornés."""

import json

import pytest

from core.intelligence.agents.dialogue import DialogueLLMAgent
from core.intelligence.internal_requests import compact_internal_resolution, resolve_internal_requests
from core.intelligence.types import LLMResponse


class CaptureModel:
    provider_name = "test"

    async def complete_json(self, messages, **kwargs):
        self.payload = json.loads(messages[-1].content)
        return LLMResponse(
            content="{}", model="test", provider="test",
            structured={"kind": "ANSWER", "answer": "Voici le résultat demandé."},
        )


@pytest.mark.asyncio
async def test_followup_uses_bounded_requested_memory_and_context() -> None:
    async def retrieve(*, query, top_k):
        assert query == "préférences" and top_k == 5
        return [
            {"id": str(index), "content": "x" * 3000, "metadata": {
                "source": "profil", "unneeded": "non transmis",
            }}
            for index in range(5)
        ]

    resolution = await resolve_internal_requests(
        memory_request={"query": "préférences"},
        context_request={"fields": ["pending_case"]},
        current_context={"pending_case": {
            "status": "DRAFT", "document": "long",
            "collected": {"missing_information": ["location"]},
        }},
        retrieve_memory=retrieve,
    )
    model = CaptureModel()
    decision = await DialogueLLMAgent(model).decide(
        "Continue", context={"outcome": {
            "status": "CONVERSATIONAL", "internal_request_resolution": resolution,
        }},
    )

    assert decision.answer == "Voici le résultat demandé."
    projected = model.payload["context"]["outcome"]["internal_request_resolution"]
    matches = projected["requests"]["memory"]["matches"]
    assert len(matches) == 3 and all(len(item["content"]) == 700 for item in matches)
    assert matches[0]["metadata"] == {"source": "profil"}
    assert projected["requests"]["context"]["state"] == {
        "pending_case": {"status": "DRAFT", "missing_information": ["location"]},
    }
    assert len(resolution["requests"]["memory"]["matches"]) == 5


def test_projection_handles_missing_results() -> None:
    assert compact_internal_resolution({}) == {"status": "not_requested", "requests": {}}
    assert compact_internal_resolution({"requests": {"memory": {"status": "unavailable"}}}) == {
        "status": "resolved", "requests": {"memory": {"status": "unavailable", "matches": []}},
    }


def test_search_projection_requires_cited_knowledge() -> None:
    resolution = {"requests": {"knowledge": {"status": "available", "evidence": [
        {"id": "a", "metadata": {"verification_status": "verified"}},
        {"id": "b", "metadata": {"verification_status": "verified", "citation": "Rapport"}},
    ]}}}
    projected = compact_internal_resolution(resolution, cited_only=True)
    assert [item["id"] for item in projected["requests"]["knowledge"]["evidence"]] == ["b"]
