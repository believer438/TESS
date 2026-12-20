"""Profils de conversation et provenance des recherches."""

import pytest

from core.intelligence.conversation_modes import conversation_profile
from core.intelligence.agents.dialogue import DialogueLLMAgent
from core.api.services.orchestrator import OrchestratorService
from core.knowledge.gate import assess_research_grounding, research_sources
from core.orchestrator.orchestrator import ProcessMessageInput
from core.types.common import TraceContext


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        ({}, "normal"),
        ({"mode": "assistant"}, "normal"),
        ({"mode": "Recherche"}, "search"),
        ({"mode": "search"}, "search"),
        ({"mode": "Réfléchir"}, "reflect"),
        ({"mode": "reflect"}, "reflect"),
        ({"analysis_mode": True}, "reflect"),
        ({"long_thinking": True}, "reflect"),
        ({"mode": "search", "analysis_mode": True}, "search"),
    ],
)
def test_conversation_profiles(context: dict, expected: str) -> None:
    assert conversation_profile(context) == expected


def test_research_requires_current_verified_cited_sources() -> None:
    evidence = [
        {"id": "a", "metadata": {"verification_status": "verified", "citation": "Rapport A"}},
        {"id": "b", "metadata": {"verification_status": "verified"}},
        {"id": "c", "metadata": {"verification_status": "verified", "source": "C", "knowledge_status": "superseded"}},
        {"id": "d", "metadata": {"verification_status": "unverified", "source": "D"}},
    ]

    result = assess_research_grounding(evidence)

    assert result.evidence_ids == ("a",)
    assert result.has_authoritative_evidence
    assert not result.must_admit_unknown
    assert assess_research_grounding(evidence[1:]).must_admit_unknown


def test_research_sources_are_unique_and_require_a_citation() -> None:
    memory = [
        {"id": "a", "metadata": {"verification_status": "verified"}},
        {"id": "a", "metadata": {"verification_status": "verified", "citation": "Rapport A"}},
        {"id": "a", "metadata": {"verification_status": "verified", "citation": "Copie"}},
    ]
    assert research_sources(memory) == [{
        "id": "a", "citation": "Rapport A", "version": None, "updated_at": None,
    }]


def test_search_context_only_includes_current_cited_sources() -> None:
    context = DialogueLLMAgent._compact_context({
        "mode": "search",
        "outcome": {"relevant_memory": [
            {"id": "a", "content": "Fait", "metadata": {
                "verification_status": "verified", "citation": "Rapport A",
            }},
            {"id": "b", "content": "Ancien", "metadata": {
                "verification_status": "verified", "source": "Rapport B",
                "knowledge_status": "superseded",
            }},
        ]},
    })

    assert context["mode_instruction"]
    assert [item["content"] for item in context["outcome"]["relevant_memory"]] == ["Fait"]


def test_normal_context_has_no_mode_instruction() -> None:
    assert "mode_instruction" not in DialogueLLMAgent._compact_context({"mode": "assistant"})


def test_classifier_answer_is_reused_only_for_a_plain_model_classified_turn() -> None:
    intent = {
        "intent_type": "general_query",
        "action_requested": False,
        "information_need": "none",
        "llm_enriched": True,
        "llm_fallback": False,
        "conversation_answer": "Bonjour, comment puis-je vous aider ?",
    }
    outcome = {
        "status": "CONVERSATIONAL",
        "verified_results": {},
        "execution_state": {"requested": False},
    }

    answer = OrchestratorService._reusable_classifier_answer(
        intent,
        profile="normal",
        dialogue_state=None,
        history=[],
        history_summary="",
        outcome=outcome,
    )

    assert answer == intent["conversation_answer"]
    assert OrchestratorService._reusable_classifier_answer(
        intent,
        profile="normal",
        dialogue_state=None,
        history=[{"role": "user", "content": "Bonjour"}],
        history_summary="",
        outcome=outcome,
    ) is None
    assert OrchestratorService._reusable_classifier_answer(
        {**intent, "llm_fallback": True},
        profile="normal",
        dialogue_state=None,
        history=[],
        history_summary="",
        outcome=outcome,
    ) is None
    assert OrchestratorService._reusable_classifier_answer(
        intent,
        profile="search",
        dialogue_state=None,
        history=[],
        history_summary="",
        outcome=outcome,
    ) is None
    assert OrchestratorService._reusable_classifier_answer(
        intent,
        profile="normal",
        dialogue_state=None,
        history=[],
        history_summary=None,
        outcome=outcome,
    ) is None
    assert OrchestratorService._reusable_classifier_answer(
        intent,
        profile="normal",
        dialogue_state=None,
        history=[],
        history_summary="",
        outcome={**outcome, "knowledge_gate": {"must_admit_unknown": True}},
    ) is None
    assert OrchestratorService._reusable_classifier_answer(
        intent,
        profile="normal",
        dialogue_state=None,
        history=[],
        history_summary="",
        outcome={**outcome, "relevant_memory": [{"content": "fait sourcé"}]},
    ) is None


@pytest.mark.asyncio
async def test_search_mode_retrieves_documents_in_core(monkeypatch) -> None:
    from agents.tess_bootstrap import bootstrap_tess

    core = bootstrap_tess().orchestrator
    calls = []

    async def classify(text, **kwargs):
        result = core.intent_engine.classify(text, resolved_text=text)
        return result.model_copy(update={
            "intent_type": "general_query", "action_requested": False,
            "required_agents": [], "metadata": {"information_need": "none"},
        })

    async def retrieve(**kwargs):
        calls.append(kwargs)
        return [{"id": "doc-1", "content": "Rapport", "metadata": {
            "verification_status": "verified", "citation": "Rapport 1",
        }}]

    monkeypatch.setattr(core, "_classify_intent", classify)
    monkeypatch.setattr(core, "_retrieve_relevant_memory", retrieve)
    result = await core.process_message(ProcessMessageInput(
        text="État du laboratoire", user_id="user-1", session_id="session-1",
        trace=TraceContext(request_id="req-1", correlation_id="corr-1"),
        context={"request_context": {"mode": "search"}},
    ))

    assert calls == [{"user_id": "user-1", "query": "État du laboratoire", "top_k": 5}]
    assert result.report["relevant_memory"][0]["id"] == "doc-1"
