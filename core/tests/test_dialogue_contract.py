"""Contrat LLM ↔ orchestrateur : le modèle propose, TESS contrôle."""

from __future__ import annotations

import pytest

from core.intelligence.agents.dialogue import DialogueLLMAgent
from core.intelligence.capabilities import build_capability_catalog, compact_capability_catalog
from core.intelligence.types import LLMResponse


class StructuredLLM:
    provider_name = "test"

    async def complete_json(self, messages, **kwargs):
        return LLMResponse(
            content="{}",
            model="test-model",
            provider="test",
            structured={
                "kind": "CAPABILITY_QUESTION",
                "intent": "call_police",
                "action": "initiate_call",
                "execute_now": True,
                "answer": "Je peux vérifier cette capacité.",
            },
        )


class RepairingLLM(StructuredLLM):
    def __init__(self):
        self.calls = 0

    async def complete_json(self, messages, **kwargs):
        self.calls += 1
        if self.calls == 1:
            return LLMResponse(
                content="{}", model="test-model", provider="test",
                structured={"kind": "INCOMPLETE_REPORT", "answer": "Il me manque des informations."},
            )
        return LLMResponse(
            content="{}", model="test-model", provider="test",
            structured={"kind": "INCOMPLETE_REPORT", "answer": "Où cela se passe-t-il ?"},
        )


@pytest.mark.asyncio
async def test_dialogue_model_can_never_authorize_execution() -> None:
    decision = await DialogueLLMAgent(StructuredLLM()).decide(
        "Est-ce que tu peux appeler la police ?",
        capabilities={"tools": [], "rules": {"llm_may_not_execute_tools": True}},
    )
    assert decision is not None
    assert decision.execute_now is False
    assert decision.kind == "CAPABILITY_QUESTION"


@pytest.mark.asyncio
async def test_dialogue_reasks_llm_for_direct_question_when_state_requires_input() -> None:
    llm = RepairingLLM()
    decision = await DialogueLLMAgent(llm).decide(
        "Je veux signaler quelque chose",
        context={"outcome": {"status": "NEEDS_INFORMATION", "missing_information": ["location"]}},
    )
    assert decision is not None
    assert "?" in decision.answer
    assert llm.calls == 2


def test_capability_catalog_contains_contract_not_secrets() -> None:
    catalog = build_capability_catalog()
    assert catalog["rules"]["llm_may_not_execute_tools"] is True
    assert catalog["rules"]["llm_may_not_claim_success_without_verified_result"] is True
    assert "api_key" not in str(catalog).lower()


def test_capability_catalog_ranks_relevant_registry_entries_without_dispatching() -> None:
    catalog = {
        "agents": [
            {
                "id": "banking-agent",
                "description": "solde et transfert bancaire",
                "domains": ["finance"],
                "available_for_real_execution": False,
            },
            {
                "id": "location-agent",
                "description": "résoudre une position et une adresse",
                "domains": ["mobility"],
                "available_for_real_execution": True,
            },
        ],
        "tools": [],
    }
    compact = compact_capability_catalog(
        catalog,
        query="Peux-tu résoudre ma position ?",
        max_agents=1,
    )
    assert compact["agents"][0]["id"] == "location-agent"


def test_safety_dialogue_rejects_vague_question() -> None:
    assert DialogueLLMAgent._is_vague_safety_answer(
        "Je comprends. Pouvez-vous me donner plus de détails ?"
    ) is True
    assert DialogueLLMAgent._is_vague_safety_answer(
        "Dans quel quartier êtes-vous ? Le danger est-il immédiat ?"
    ) is False
