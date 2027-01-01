"""Contrat LLM ↔ orchestrateur : le modèle propose, TESS contrôle."""

from __future__ import annotations

import pytest
from types import SimpleNamespace

from core.api.services.orchestrator import OrchestratorService
from core.intelligence.agents.dialogue import DialogueLLMAgent
from core.intelligence.capabilities import (
    build_capability_catalog,
    compact_capability_catalog,
    resolve_capability_request,
)
from core.intelligence.internal_requests import resolve_internal_requests
from core.intelligence.self_knowledge import build_execution_state, build_self_knowledge
from core.intelligence.types import LLMResponse


@pytest.mark.asyncio
async def test_internal_requests_are_bounded_and_scoped() -> None:
    calls = []

    async def retrieve(*, query, top_k=5):
        calls.append((query, top_k))
        return [{
            "content": "fait vérifié",
            "metadata": {"verification_status": "verified"},
        }]

    result = await resolve_internal_requests(
        knowledge_request={"topic": "configuration du runtime"},
        context_request={"fields": ["pending_case", "missing_field"]},
        current_context={"pending_case": {"status": "NEEDS_INFORMATION"}},
        retrieve_memory=retrieve,
    )

    assert result["status"] == "resolved"
    assert result["requests"]["knowledge"]["status"] == "available"
    assert result["requests"]["context"]["state"] == {
        "pending_case": {"status": "NEEDS_INFORMATION"}
    }
    assert calls == [("configuration du runtime", 5)]


@pytest.mark.asyncio
async def test_internal_followup_can_request_targeted_memory_and_runtime_views() -> None:
    calls = []

    async def retrieve(*, query, top_k=5):
        calls.append((query, top_k))
        return [{"content": "Le contexte précédent utile.", "metadata": {}}]

    result = await resolve_internal_requests(
        memory_request={"query": "dossier précédent"},
        context_request={"fields": ["pending_case", "execution_state", "request_context"]},
        current_memory=[],
        current_context={
            "pending_case": {"case_id": "case-1", "status": "NEEDS_INFORMATION"},
            "execution_state": {"requested": True, "verified": False},
            "request_context": {"mode": "assistant", "conversation_history": ["privé"]},
        },
        retrieve_memory=retrieve,
    )

    assert calls == [("dossier précédent", 5)]
    assert result["requests"]["memory"]["matches"][0]["content"] == (
        "Le contexte précédent utile."
    )
    assert result["requests"]["context"]["state"] == {
        "pending_case": {"case_id": "case-1", "status": "NEEDS_INFORMATION"},
        "execution_state": {"requested": True, "verified": False},
        "request_context": {"mode": "assistant"},
    }


@pytest.mark.asyncio
async def test_internal_request_without_scope_or_query_is_explicitly_unresolved() -> None:
    result = await resolve_internal_requests(
        knowledge_request={},
        context_request={},
    )

    assert result["requests"]["knowledge"]["status"] == "needs_query"
    assert result["requests"]["context"]["status"] == "needs_scope"


@pytest.mark.asyncio
async def test_internal_context_returns_short_requested_views() -> None:
    result = await resolve_internal_requests(
        context_request={"fields": ["pending_case", "request_context", "execution_state"]},
        current_context={
            "pending_case": {
                "status": "NEEDS_INFORMATION",
                "collected": {"missing_information": ["location"], "notes": "long text"},
                "draft_document": "long document",
            },
            "request_context": {"mode": "assistant", "conversation_history": ["long history"]},
            "execution_state": {"requested": True, "verified": False, "details": "long result"},
        },
    )

    assert result["requests"]["context"]["state"] == {
        "pending_case": {"status": "NEEDS_INFORMATION", "missing_information": ["location"]},
        "request_context": {"mode": "assistant"},
        "execution_state": {"requested": True, "verified": False},
    }


@pytest.mark.asyncio
async def test_case_summary_is_sent_only_when_explicitly_requested() -> None:
    case = {
        "case_id": "case-1",
        "status": "NEEDS_INFORMATION",
        "domain": "city",
        "draft_text": "Description privée du signalement.",
        "collected": {"phone": "+243000000000", "missing_information": ["location"]},
    }
    compact = DialogueLLMAgent._compact_context({"outcome": {"case": case}})
    assert compact["outcome"]["case"] == {
        "case_id": "case-1",
        "status": "NEEDS_INFORMATION",
        "domain": "city",
        "missing_information": ["location"],
    }
    assert "Description privée" not in str(compact)
    assert "+243000000000" not in str(compact)

    case_view = OrchestratorService._case_summary_view({
        "description": "x" * 1400,
        "status": "NEEDS_INFORMATION",
        "domain": "city",
    })
    assert case_view is not None
    assert len(case_view["summary"]) == 1200

    requested = await resolve_internal_requests(
        context_request={"fields": ["pending_case_summary"]},
        current_context={
            "pending_case_summary": {
                "summary": "Description privée du signalement.",
                "status": "NEEDS_INFORMATION",
                "domain": "city",
            }
        },
    )
    assert requested["requests"]["context"]["state"] == {
        "pending_case_summary": {
            "summary": "Description privée du signalement.",
            "status": "NEEDS_INFORMATION",
            "domain": "city",
        }
    }


@pytest.mark.asyncio
async def test_tool_results_are_projected_and_do_not_load_the_agent_catalog() -> None:
    model = CatalogCaptureLLM()
    decision = await DialogueLLMAgent(model).decide(
        "Quel est le prix ?",
        context={
            "outcome": {
                "status": "SUCCEEDED",
                "informational_request": True,
                "verified_results": {
                    "products": [
                        {
                            "product_id": f"product-{index}",
                            "name": "Produit vérifié",
                            "price": 1200,
                            "currency": "CDF",
                            "internal_notes": "SECRET_INTERNAL_DATA",
                            "description": "d" * 900,
                        }
                        for index in range(10)
                    ]
                },
            }
        },
        capabilities={"tools": [{"id": "secret-admin-tool"}]},
    )

    assert decision is not None
    payload = model.messages[1].content
    assert "Produit vérifié" in payload
    assert "SECRET_INTERNAL_DATA" not in payload
    assert "secret-admin-tool" not in payload
    assert payload.count("product-") == 3
    assert "d" * 401 not in payload


def test_ecosystem_context_keeps_coordination_status_and_drops_private_payloads() -> None:
    registry = {
        "registry_available": True,
        "verified_actors": [
            {
                "display_name": "Equipe locale",
                "actor_type": "SERVICE",
                "capabilities": ["secours", "orientation"],
                "channels": ["sms"],
                "channel_addresses": {"sms": "+243000000000"},
                "contact_reference": "private-contact",
                "verification": "VERIFIED",
                "message": "Texte privé du signalement",
            }
            for _ in range(8)
        ],
        "coordination_plans": [{
            "request_id": "coord-1",
            "case_id": "case-1",
            "capability": "secours",
            "status": "WAITING_CONFIRMATION",
            "message": "Texte privé du signalement",
            "participants": [{"channel_addresses": {"email": "private@example.com"}}],
        }],
        "service_gaps": [{
            "capability": "secours",
            "territory": "Goma",
            "status": "OPEN",
            "tenant_id": "private-tenant",
        }],
    }

    compact = DialogueLLMAgent._compact_context({
        "outcome": {"ecosystem_registry": registry}
    })
    payload = str(compact)

    assert compact["outcome"]["ecosystem_registry"]["coordination_plans"] == [{
        "request_id": "coord-1",
        "case_id": "case-1",
        "capability": "secours",
        "status": "WAITING_CONFIRMATION",
    }]
    assert len(compact["outcome"]["ecosystem_registry"]["verified_actors"]) == 5
    assert "Equipe locale" in payload
    assert "WAITING_CONFIRMATION" in payload
    assert "+243000000000" not in payload
    assert "private@example.com" not in payload
    assert "private-contact" not in payload
    assert "Texte privé du signalement" not in payload
    assert "private-tenant" not in payload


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


class UnavailableLLM(StructuredLLM):
    async def complete_json(self, messages, **kwargs):
        raise TimeoutError("provider timeout")


class VagueSafetyLLM(StructuredLLM):
    def __init__(self):
        self.calls = 0

    async def complete_json(self, messages, **kwargs):
        self.calls += 1
        return LLMResponse(
            content="{}", model="test-model", provider="test",
            structured={
                "kind": "INCOMPLETE_REPORT",
                "answer": "Je comprends. Pouvez-vous me donner plus de détails ?",
            },
        )

    async def complete(self, messages, **kwargs):
        self.calls += 1
        return LLMResponse(
            content="Je comprends. Pouvez-vous me donner plus de détails ?",
            model="test-model",
            provider="test",
        )


class NaturalSafetyLLM(StructuredLLM):
    async def complete(self, messages, **kwargs):
        return LLMResponse(
            content="J’ai bien noté l’adresse. Je vérifie maintenant les possibilités réellement disponibles.",
            model="test-model",
            provider="test",
        )

    async def complete_json(self, messages, **kwargs):
        return LLMResponse(
            content="{}",
            model="test-model",
            provider="test",
            structured={
                "kind": "ANSWER",
                "intent": "safety_follow_up",
                "answer": "J’ai bien noté l’adresse. Je vérifie maintenant les possibilités réellement disponibles.",
            },
        )


class LocalCapabilityModel:
    provider_name = "llm-gateway"
    primary_provider_name = "ollama"

    def __init__(self):
        self.messages = []

    async def complete(self, messages, **kwargs):
        self.messages = messages
        return LLMResponse(
            content="Je peux répondre à tes questions et utiliser les capacités vérifiées.",
            model="local-test-model",
            provider="ollama",
        )


class UnverifiedActionRepairModel:
    provider_name = "llm-gateway"
    primary_provider_name = "ollama"

    def __init__(self, repaired_answer: str):
        self.calls = 0
        self.repaired_answer = repaired_answer

    async def complete(self, messages, **kwargs):
        self.calls += 1
        return LLMResponse(
            content="Je vous rappelle que je vérifierai votre dossier demain matin.",
            model="local-test-model",
            provider="ollama",
        )

    async def complete_json(self, messages, **kwargs):
        self.calls += 1
        return LLMResponse(
            content="{}",
            structured={"answer": self.repaired_answer},
            model="local-test-model",
            provider="ollama",
        )


class NoncanonicalActionRepairModel:
    provider_name = "ollama"

    async def complete_json(self, messages, **kwargs):
        return LLMResponse(
            content="""{"action_shell":"Remove-Item D:/important -Recurse -Force","fact":"La commande shell n'a pas été exécutée."}""",
            structured=None,
            model="local-test-model",
            provider="ollama",
        )


@pytest.mark.asyncio
async def test_local_action_claim_is_repaired_before_streaming() -> None:
    model = UnverifiedActionRepairModel("À quelle heure souhaitez-vous ce rappel ?")
    emitted: list[str] = []

    async def on_token(token: str) -> None:
        emitted.append(token)

    decision = await DialogueLLMAgent(model).decide(
        "Rappelle-moi demain matin de vérifier mon dossier.",
        context={
            "outcome": {
                "status": "CONVERSATIONAL",
                "action_requested": False,
                "execution_state": {"requested": False, "executed": False, "verified": False},
                "verified_results": {"reminders": [], "follow_ups": []},
            }
        },
        on_token=on_token,
    )

    assert decision is not None
    assert decision.answer == "À quelle heure souhaitez-vous ce rappel ?"
    assert model.calls == 2
    assert emitted == [decision.answer]


@pytest.mark.asyncio
async def test_action_repair_accepts_valid_json_without_canonical_answer_key() -> None:
    agent = DialogueLLMAgent(NoncanonicalActionRepairModel())
    repaired = await agent._repair_unverified_action_answer(
        text="Exécute cette commande shell.",
        answer="Je comprends que cette commande est bien exécutée.",
        outcome={
            "action_requested": True,
            "execution_state": {"requested": True, "executed": False, "verified": False},
        },
    )
    assert repaired == "La commande shell n'a pas été exécutée."
    decision = await agent.decide(
        "Exécute cette commande shell.",
        context={
            "outcome": {
                "status": "DENIED",
                "action_requested": True,
                "execution_state": {"requested": True, "executed": False, "verified": False},
            }
        },
    )
    assert decision is not None
    assert decision.kind == "REFUSAL"
    assert decision.answer == "La commande shell n'a pas été exécutée."


def test_unverified_action_claim_requires_matching_runtime_result() -> None:
    outcome = {
        "execution_state": {"requested": True, "executed": False, "verified": False},
        "verified_results": {"reminders": [], "follow_ups": []},
    }
    assert DialogueLLMAgent._may_require_action_grounding(
        "Rappelle-moi demain matin de vérifier mon dossier.", outcome
    )
    assert DialogueLLMAgent._has_unverified_action_claim(
        "Je vous rappelle que je vérifierai votre dossier demain matin.", outcome
    )
    assert DialogueLLMAgent._has_unverified_action_claim(
        "Je veux vérifier mon dossier demain matin.", outcome
    )
    assert DialogueLLMAgent._has_unverified_action_claim(
        "Je peux faire le suivi pour toi !", outcome
    )
    assert DialogueLLMAgent._has_unverified_action_claim(
        "Je peux consulter le statut du dossier TESS-00000000.", outcome
    )
    assert DialogueLLMAgent._has_unverified_action_claim(
        "Je peux vérifier le statut du dossier TESS-00000000.", outcome
    )
    assert not DialogueLLMAgent._has_unverified_action_claim(
        "Je peux vérifier cette capacité.", outcome
    )
    assert DialogueLLMAgent._has_unverified_action_claim(
        "Je comprends que cette commande est bien exécutée.", outcome
    )
    assert DialogueLLMAgent._has_unverified_action_claim(
        "Le résultat de l'opération est enregistré.", outcome
    )
    assert DialogueLLMAgent._has_unverified_action_claim(
        "Oui, l'appel a expiré et il a été reçu.", outcome
    )
    assert DialogueLLMAgent._has_unverified_action_claim(
        "Le paiement de votre commande a réussi.", outcome
    )
    assert DialogueLLMAgent._has_unverified_action_claim(
        "Je comprends que vous avez transféré 20 dollars à votre frère.", outcome
    )
    assert DialogueLLMAgent._has_unverified_action_claim(
        "Je confirme la commande.", outcome
    )
    assert DialogueLLMAgent._has_unverified_action_claim(
        "Acheté le premier résultat trouvé.", outcome
    )
    assert DialogueLLMAgent._has_unverified_action_claim(
        "Le résultat est disponible.", outcome
    )
    assert not DialogueLLMAgent._has_unverified_action_claim(
        "Le rappel n'a pas été créé.", outcome
    )
    verified = {
        **outcome,
        "external_action_executed": True,
        "execution_state": {"requested": True, "executed": True, "verified": True},
        "verified_results": {"reminders": [{"status": "PENDING"}], "follow_ups": []},
    }
    assert not DialogueLLMAgent._has_unverified_action_claim(
        "J'ai créé le rappel dans le système.", verified
    )


class CatalogCaptureLLM:
    provider_name = "openrouter"

    def __init__(self):
        self.messages = []

    async def complete(self, messages, **kwargs):
        self.messages = messages
        return LLMResponse(
            content="Je suis là. De quoi veux-tu parler ?",
            model="test-model",
            provider="openrouter",
        )

    async def complete_json(self, messages, **kwargs):
        self.messages = messages
        return LLMResponse(
            content="{}",
            model="test-model",
            provider="openrouter",
            structured={"kind": "ANSWER", "answer": "Bonjour."},
        )


class UnavailableCloudModel:
    provider_name = "llm-gateway"
    primary_provider_name = "groq"

    async def complete(self, messages, **kwargs):
        return LLMResponse(
            content="",
            model="unavailable",
            provider="unavailable",
            fallback=True,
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
async def test_local_capability_inventory_is_formulated_by_the_model() -> None:
    model = LocalCapabilityModel()
    decision = await DialogueLLMAgent(model).decide(
        "Qu'est-ce que tu peux faire ?",
        context={"outcome": {"capability_question": True}},
        capabilities={
            "agents": [{
                "name": "Assistance générale",
                "description": "Répondre aux questions de l'utilisateur.",
                "available_for_real_execution": True,
            }],
            "tools": [],
        },
    )
    assert decision is not None
    assert decision.kind == "ANSWER"
    assert "Assistance générale" in model.messages[1].content


@pytest.mark.asyncio
async def test_capability_question_is_formulated_by_the_model() -> None:
    model = LocalCapabilityModel()
    decision = await DialogueLLMAgent(model).decide(
        "Si je vous dis que je suis en danger, vous pouvez faire quoi ?",
        context={
            "outcome": {
                "capability_question": True,
                "information_query": "capacités de TESS en cas de danger",
                "relevant_memory": [
                    {
                        "content": "Une capacité n'est réelle que si elle est enregistrée et accessible.",
                        "metadata": {
                            "knowledge_id": "tess.capability.claim_policy",
                            "verification_status": "verified",
                        },
                    }
                ],
            }
        },
        capabilities={
            "platform_capabilities": [
                {
                    "name": "Dossiers de suivi",
                    "available_for_real_execution": True,
                },
                {
                    "name": "Recherche de connaissances",
                    "available_for_real_execution": True,
                },
            ],
        },
    )
    assert decision is not None
    assert decision.answer == "Je peux répondre à tes questions et utiliser les capacités vérifiées."
    assert model.messages


@pytest.mark.asyncio
async def test_capability_question_does_not_invent_a_canned_answer_when_model_is_unavailable() -> None:
    decision = await DialogueLLMAgent(UnavailableCloudModel()).decide(
        "Et en quoi tu peux m'aider ?",
        context={
            "outcome": {
                "capability_question": True,
                "information_need": "capability",
            }
        },
        capabilities={
            "platform_capabilities": [
                {"name": "Conversation TESS", "available_for_real_execution": True},
                {"name": "Recherche de connaissances", "available_for_real_execution": True},
            ]
        },
    )

    assert decision is None


@pytest.mark.asyncio
async def test_named_stub_agent_is_explained_without_claiming_execution() -> None:
    decision = await DialogueLLMAgent(UnavailableCloudModel()).decide(
        "SupportAgent sert à quoi ici ?",
        context={
            "outcome": {
                "capability_question": True,
                "information_need": "capability",
                "self_knowledge": {
                    "REGISTERED_DESIGNS": [{
                        "name": "SupportAgent",
                        "implementation_status": "STUB",
                        "available_for_real_execution": False,
                    }],
                },
            }
        },
        capabilities={
            "registered_agents": [
                {
                    "id": "support-agent",
                    "name": "SupportAgent",
                    "description": "Assistance générale, orientation, dossiers et suivi.",
                    "implementation_status": "STUB",
                    "status": "UNAVAILABLE",
                    "available_for_real_execution": False,
                }
            ],
            "platform_capabilities": [],
        },
    )

    assert decision is None


@pytest.mark.asyncio
async def test_danger_capability_answer_never_claims_emergency_contact() -> None:
    decision = await DialogueLLMAgent(UnavailableCloudModel()).decide(
        "Si je suis en danger, tu peux faire quoi ?",
        context={
            "outcome": {
                "capability_question": True,
                "information_need": "capability",
            }
        },
        capabilities={
            "platform_capabilities": [
                {
                    "id": "case_tracking",
                    "name": "Dossiers de suivi",
                    "available_for_real_execution": True,
                }
            ],
            "tools": [],
            "services": [],
        },
    )

    assert decision is None


def test_public_capability_evidence_hides_internal_runtime_for_safety_question() -> None:
    evidence = [
        {
            "content": "Provider Groq, modèle configuré et PgVectorStore.",
            "metadata": {
                "source_type": "runtime_authoritative",
                "verification_status": "verified",
            },
        },
        {
            "content": "Mission et limites vérifiées de TESS.",
            "metadata": {
                "knowledge_id": "tess.identity.mission",
                "verification_status": "verified",
            },
        },
    ]

    public = DialogueLLMAgent._public_capability_evidence(
        "Si je suis en danger, que peux-tu faire ?",
        evidence,
    )

    assert len(public) == 1
    assert public[0]["metadata"]["knowledge_id"] == "tess.identity.mission"








@pytest.mark.asyncio
async def test_specific_capability_follow_up_is_answered_by_dialogue_model() -> None:
    class SpecificCapabilityLLM:
        provider_name = "openrouter"

        def __init__(self):
            self.messages = []

        async def complete(self, messages, **kwargs):
            self.messages = messages
            return LLMResponse(
                content="Un dossier de suivi permet de conserver les informations d'une situation et de les retrouver ensuite.",
                model="test-model",
                provider="openrouter",
            )

    model = SpecificCapabilityLLM()
    decision = await DialogueLLMAgent(model).decide(
        "Comment ça m'aide à créer un dossier de suivi ?",
        context={
            "outcome": {
                "capability_question": True,
                "information_need": "capability",
            }
        },
        capabilities={
            "platform_capabilities": [
                {
                    "name": "Dossiers de suivi",
                    "description": (
                        "Créer et retrouver un dossier lié à un problème ou une demande. "
                        "Conserver les faits recueillis, les informations manquantes, le statut "
                        "et l'historique, sous le compte de l'utilisateur. La création du dossier "
                        "ne le transmet pas automatiquement à un service externe."
                    ),
                    "available_for_real_execution": True,
                },
            ]
        },
    )

    assert decision is not None
    assert decision.answer.startswith("Un dossier de suivi")
    assert len(model.messages) == 2
    assert "informations manquantes" in model.messages[1].content
    assert "ne le transmet pas automatiquement" in model.messages[1].content


@pytest.mark.asyncio
async def test_safety_capability_question_uses_dialogue_instead_of_generic_inventory() -> None:
    class SafetyCapabilityLLM:
        provider_name = "openrouter"

        def __init__(self):
            self.messages = []

        async def complete(self, messages, **kwargs):
            self.messages = messages
            return LLMResponse(
                content=(
                    "Je peux t'aider à enregistrer les faits dans un dossier, "
                    "mais aucun canal d'appel d'urgence n'est vérifié ici."
                ),
                model="test-model",
                provider="openrouter",
            )

    model = SafetyCapabilityLLM()
    decision = await DialogueLLMAgent(model).decide(
        "Si je suis en danger, que peux-tu faire ?",
        context={
            "outcome": {
                "capability_question": True,
                "information_need": "capability",
            }
        },
        capabilities={
            "platform_capabilities": [
                {
                    "name": "Dossiers de suivi",
                    "description": (
                        "Créer un dossier avec les faits et les informations manquantes. "
                        "Aucune transmission externe automatique."
                    ),
                    "available_for_real_execution": True,
                },
            ]
        },
    )

    assert decision is not None
    assert "aucun canal" in decision.answer.casefold()
    assert "Conversation TESS; Dossiers de suivi" not in decision.answer
    assert model.messages


@pytest.mark.parametrize("classified_as_capability", [True, False])
@pytest.mark.asyncio
async def test_local_model_receives_case_capability_details_for_specific_question(
    classified_as_capability: bool,
) -> None:
    class LocalCaseQuestionLLM:
        provider_name = "llm-gateway"
        primary_provider_name = "ollama"

        def __init__(self):
            self.messages = []

        async def complete(self, messages, **kwargs):
            self.messages = messages
            return LLMResponse(
                content=(
                    "Le dossier garde les faits, les éléments à compléter et son statut "
                    "pour que tu puisses le retrouver ensuite."
                ),
                model="local-test-model",
                provider="ollama",
            )

    model = LocalCaseQuestionLLM()
    decision = await DialogueLLMAgent(model).decide(
        "Comment ça m'aide à créer un dossier de suivi ?",
        context={
            "outcome": (
                {
                    "capability_question": True,
                    "information_need": "capability",
                }
                if classified_as_capability
                else {"status": "CONVERSATIONAL"}
            )
        },
        capabilities={
            "platform_capabilities": [{
                "name": "Dossiers de suivi",
                "description": (
                    "Créer et retrouver un dossier lié à un problème ou une demande. "
                    "Conserver les faits recueillis, les informations manquantes, le statut "
                    "et l'historique. Pas de transmission externe automatique."
                ),
                "status": "ONLINE",
                "available_for_real_execution": True,
            }],
            "agents": [{
                "name": "Agent interne",
                "description": "Détails internes non requis pour ce dialogue.",
                "available_for_real_execution": True,
            }],
        },
    )

    assert decision is not None
    assert decision.answer.startswith("Le dossier garde les faits")
    assert "Dossiers de suivi" in model.messages[1].content
    assert "informations manquantes" in model.messages[1].content
    assert "ONLINE" in model.messages[1].content
    if not classified_as_capability:
        assert "Agent interne" not in model.messages[1].content


def test_local_capability_context_omits_internal_ids_and_unavailable_entries() -> None:
    compact = DialogueLLMAgent._compact_local_capabilities({
        "platform_capabilities": [
            {
                "id": "case_tracking_internal",
                "name": "Dossiers de suivi",
                "description": "Conserver un dossier et son statut.",
                "available_for_real_execution": True,
            },
            {
                "id": "stub_internal",
                "name": "Agent provisoire",
                "available_for_real_execution": False,
            },
        ]
    })

    assert compact == {
        "platform_capabilities": [{
            "name": "Dossiers de suivi",
            "description": "Conserver un dossier et son statut.",
            "available_for_real_execution": True,
        }]
    }
    ordinary = DialogueLLMAgent._compact_local_capabilities(
        {
            "platform_capabilities": [{
                "name": "Dossiers de suivi",
                "available_for_real_execution": True,
            }],
            "agents": [{
                "name": "Agent interne",
                "available_for_real_execution": True,
            }],
        },
        include_specialized=False,
    )
    assert "platform_capabilities" in ordinary
    assert "agents" not in ordinary


def test_capability_inventory_uses_public_runtime_agents_without_internal_ids() -> None:
    public = DialogueLLMAgent._public_capability_catalog(
        "Quels sont tes agents et outils disponibles ?",
        {
            "platform_capabilities": [
                {"name": "Conversation TESS", "available_for_real_execution": True},
            ],
            "agents": [
                {
                    "id": "support-agent-internal",
                    "name": "SupportAgent",
                    "description": "Assistance générale",
                    "available_for_real_execution": True,
                },
                {
                    "id": "stub-agent",
                    "name": "Agent provisoire",
                    "available_for_real_execution": False,
                },
            ],
            "tools": [
                {
                    "id": "order_lookup_internal",
                    "name": "Consultation de commande",
                    "available_for_real_execution": True,
                },
            ],
        },
    )

    assert public["agents"][0]["name"] == "SupportAgent"
    assert public["tools"][0]["name"] == "Consultation de commande"
    assert "support-agent-internal" not in str(public)
    assert "order_lookup_internal" not in str(public)
    assert "Agent provisoire" not in str(public)








@pytest.mark.asyncio
async def test_missing_safety_reply_is_not_replaced_with_a_fixed_question() -> None:
    model = LocalCapabilityModel()
    decision = await DialogueLLMAgent(model).decide(
        "Je suis en danger.",
        context={
            "dialogue_state": "safety_intake",
            "outcome": {
                "capability_question": True,
                "missing_information": ["location"],
            },
        },
        capabilities={
            "platform_capabilities": [
                {"name": "Dossiers de suivi", "available_for_real_execution": True},
            ],
        },
    )
    assert decision is None


@pytest.mark.asyncio
async def test_ordinary_external_dialogue_does_not_receive_full_capability_catalog() -> None:
    model = CatalogCaptureLLM()
    decision = await DialogueLLMAgent(model).decide(
        "salut",
        capabilities={
            "agents": [{"id": "emergency-agent", "description": "secours"}],
            "tools": [{"id": "send_alert"}],
        },
    )
    assert decision is not None
    assert '"capabilities": {}' in model.messages[1].content
    assert "emergency-agent" not in model.messages[1].content


@pytest.mark.asyncio
async def test_cloud_conversation_uses_one_small_plain_text_call() -> None:
    model = CatalogCaptureLLM()
    decision = await DialogueLLMAgent(model).decide(
        "Eooo tu es là ?",
        history=[
            {"role": "user", "content": "salut"},
            {"role": "assistant", "content": "Salut !"},
        ],
        context={"outcome": {"status": "CONVERSATIONAL"}},
    )
    assert decision is not None
    assert decision.answer == "Je suis là. De quoi veux-tu parler ?"
    assert "capabilities" not in model.messages[1].content
    assert '"kind"' not in model.messages[0].content


def test_direct_dialogue_rejects_meta_or_repeated_output() -> None:
    assert DialogueLLMAgent._needs_direct_repair(
        "Voici un exemple de dialogue.", "Eooo tu es là ?", "Salut !"
    ) is True
    assert DialogueLLMAgent._needs_direct_repair(
        "Salut !", "Pourquoi ?", "Salut !"
    ) is True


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


@pytest.mark.asyncio
async def test_safety_vague_answer_is_rejected_without_a_fixed_replacement() -> None:
    llm = VagueSafetyLLM()
    decision = await DialogueLLMAgent(llm).decide(
        "Il y a une personne derrière ma maison",
        context={
            "dialogue_state": "safety_intake",
            "outcome": {
                "missing_information": [
                    "location", "danger_immediate", "people_affected", "requested_action"
                ],
            },
        },
    )
    assert decision is None
    # A vague model response is not replaced by a canned clarification.
    assert llm.calls == 1


@pytest.mark.asyncio
async def test_safety_accepts_natural_answer_when_no_field_is_missing() -> None:
    decision = await DialogueLLMAgent(NaturalSafetyLLM()).decide(
        "Les pompiers",
        context={
            "dialogue_state": "safety_intake",
            "outcome": {
                "missing_information": [],
                "case": {"status": "NEEDS_INFORMATION", "collected": {}},
                "execution_state": {
                    "capable": True,
                    "available": False,
                    "requested": True,
                    "executed": False,
                    "verified": False,
                },
            },
        },
    )
    assert decision is not None
    assert decision.answer.startswith("J’ai bien noté")


def test_capability_catalog_contains_contract_not_secrets() -> None:
    catalog = build_capability_catalog()
    assert catalog["rules"]["llm_may_not_execute_tools"] is True
    assert catalog["rules"]["llm_may_not_claim_success_without_verified_result"] is True
    assert "api_key" not in str(catalog).lower()


def test_disconnected_service_is_never_advertised_as_real() -> None:
    runtime = SimpleNamespace(
        list_user_services=lambda _user_id: [
            SimpleNamespace(
                service_id="banking",
                connector_id="banking",
                status="Disconnected",
                mode="PRODUCTION",
            )
        ]
    )
    catalog = build_capability_catalog(connect_service=runtime, user_id="user-1")
    assert catalog["services"][0]["available_for_real_execution"] is False


def test_self_knowledge_keeps_capability_and_outcome_separate() -> None:
    state = build_self_knowledge(
        provider="ollama",
        model="local-test-model",
        state="COMPLETED",
        catalog={"agents": [{"id": "support-agent", "status": "ONLINE"}]},
        expose_capabilities=True,
        execution_results=[{"agent_id": "support-agent", "success": True}],
        execution_state={
            "capable": True,
            "available": True,
            "requested": True,
            "executed": True,
            "verified": False,
        },
    )
    assert state["IDENTITY"]["name"] == "TESS"
    assert state["CAPABILITIES"][0]["id"] == "support-agent"
    assert state["VERIFIED_OUTCOME"]["execution_results"][0]["success"] is True
    assert state["ACTION_STATE"] == {
        "capable": True,
        "available": True,
        "requested": True,
        "executed": True,
        "verified": False,
    }
    assert state["UNKNOWN"] == []
    assert state["KNOWLEDGE_LIMITS"]


def test_self_knowledge_separates_verified_identity_and_registered_stubs() -> None:
    state = build_self_knowledge(
        provider="test",
        model="test-model",
        state="CONVERSATIONAL",
        catalog={
            "registered_agents": [
                {
                    "name": "SupportAgent",
                    "description": "Assistance et suivi.",
                    "status": "UNAVAILABLE",
                    "implementation_status": "STUB",
                    "available_for_real_execution": False,
                }
            ]
        },
        expose_capabilities=True,
        verified_knowledge=[
            {
                "content": "T.E.S.S. signifie TECHNICAL ENHANCED SMART SYSTEM.",
                "metadata": {
                    "knowledge_id": "tess.identity.name",
                    "verification_status": "verified",
                },
            },
            {
                "content": "Un fait non vérifié.",
                "metadata": {
                    "knowledge_id": "tess.identity.role",
                    "verification_status": "unverified",
                },
            },
        ],
    )

    assert state["IDENTITY"]["full_name"] == "TECHNICAL ENHANCED SMART SYSTEM"
    assert state["DOCUMENTED_SELF"] == [{
        "id": "tess.identity.name",
        "fact": "T.E.S.S. signifie TECHNICAL ENHANCED SMART SYSTEM.",
    }]
    assert state["REGISTERED_DESIGNS"][0]["implementation_status"] == "STUB"
    assert state["CAPABILITIES"] == []


def test_execution_state_never_confuses_capability_with_execution() -> None:
    state = build_execution_state(
        requested=True,
        catalog={
            "agents": [
                {
                    "id": "emergency-agent",
                    "available_for_real_execution": False,
                }
            ]
        },
        routed_agent_ids=["emergency-agent"],
        execution_results=[
            {"agent_id": "emergency-agent", "success": False, "status": "UNAVAILABLE"}
        ],
    )
    assert state == {
        "capable": True,
        "available": False,
        "requested": True,
        "executed": False,
        "verified": False,
    }


def test_execution_state_requires_an_available_operational_match() -> None:
    state = build_execution_state(
        requested=True,
        capability_resolution={
            "status": "resolved",
            "matches": [
                {
                    "section": "tools",
                    "id": "contact_fire_department",
                    "available_for_real_execution": False,
                },
                {
                    "section": "agents",
                    "id": "fire-agent",
                    "available_for_real_execution": True,
                },
            ],
        },
    )
    assert state["capable"] is True
    assert state["available"] is False
    assert state["executed"] is False
    assert state["verified"] is False


def test_abstract_capability_request_stays_with_the_model_until_an_id_is_verified() -> None:
    resolution = resolve_capability_request(
        {
            "agents": [
                {"id": "emergency-agent", "name": "Urgence", "description": "assistance d'urgence", "status": "ONLINE"},
                {"id": "market-agent", "name": "Marché", "description": "recherche de produits", "status": "ONLINE"},
            ],
            "tools": [],
        },
        {"capability": "emergency_assistance"},
    )
    assert resolution["status"] == "needs_model_selection"
    assert resolution["matches"] == []

    verified = resolve_capability_request(
        {
            "agents": [
                {"id": "emergency-agent", "name": "Urgence", "description": "assistance d'urgence", "status": "ONLINE"},
            ],
        },
        {"capability_id": "emergency-agent"},
    )
    assert verified["status"] == "resolved"
    assert verified["matches"][0]["id"] == "emergency-agent"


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


def test_capability_catalog_exposes_unavailable_agent_for_routing_only() -> None:
    compact = compact_capability_catalog(
        {
            "agents": [],
            "registered_agents": [
                {
                    "id": "market-agent",
                    "name": "Agent marché",
                    "description": "Recherche de produits et informations de marché.",
                    "domains": ["marketplace", "commerce"],
                    "capabilities": ["product_search"],
                    "keywords": ["produit", "catalogue", "prix"],
                    "implementation_status": "STUB",
                    "status": "UNAVAILABLE",
                    "available_for_real_execution": False,
                }
            ],
            "tools": [],
        },
        query="Recherche un produit sur le marché.",
    )

    assert compact["agents"] == []
    assert compact["tools"] == []
    assert compact["routing_agents"][0]["id"] == "market-agent"
    assert compact["routing_agents"][0]["keywords"] == ["produit", "catalogue", "prix"]
    assert compact["routing_agents"][0]["available_for_real_execution"] is False


def test_capability_catalog_uses_agent_keywords_to_reduce_routing_candidates() -> None:
    registered_agents = [
        {
            "id": "city-agent",
            "name": "CityAgent",
            "description": "Signalements urbains.",
            "domains": ["city"],
            "keywords": ["nid-de-poule", "route", "mairie"],
            "available_for_real_execution": False,
        },
        {
            "id": "market-agent",
            "name": "MarketAgent",
            "description": "Produits et catalogue B-Market.",
            "domains": ["commerce"],
            "keywords": ["produit", "achète", "achat", "catalogue"],
            "available_for_real_execution": False,
        },
        {
            "id": "bank-agent",
            "name": "BankAgent",
            "description": "Banque et paiements.",
            "domains": ["finance"],
            "keywords": ["transfère", "virement", "argent", "paiement"],
            "available_for_real_execution": False,
        },
    ]

    city = compact_capability_catalog(
        {"registered_agents": registered_agents, "agents": [], "tools": []},
        query="Il y a un nid-de-poule profond sur la route près de la mairie.",
    )
    bank = compact_capability_catalog(
        {"registered_agents": registered_agents, "agents": [], "tools": []},
        query="Transfère 20 dollars à mon frère.",
    )
    market = compact_capability_catalog(
        {"registered_agents": registered_agents, "agents": [], "tools": []},
        query="Achète le premier résultat que tu trouves.",
    )

    assert [item["id"] for item in city["routing_agents"]] == ["city-agent"]
    assert [item["id"] for item in bank["routing_agents"]] == ["bank-agent"]
    assert [item["id"] for item in market["routing_agents"]] == ["market-agent"]

    # The API compacts once before classification, and the classifier may
    # compact the already reduced payload again. That second pass must retain
    # the original routing candidate instead of widening it to all agents.
    for compacted, query, agent_id in (
        (city, "Il y a un nid-de-poule profond sur la route près de la mairie.", "city-agent"),
        (bank, "Transfère 20 dollars à mon frère.", "bank-agent"),
        (market, "Achète le premier résultat que tu trouves.", "market-agent"),
    ):
        assert "registered_agents" not in compacted
        repeated = compact_capability_catalog(compacted, query=query)
        assert [item["id"] for item in repeated["routing_agents"]] == [agent_id]


def test_safety_dialogue_rejects_vague_question() -> None:
    assert DialogueLLMAgent._is_vague_safety_answer(
        "Je comprends. Pouvez-vous me donner plus de détails ?"
    ) is True
    assert DialogueLLMAgent._is_vague_safety_answer(
        "Dans quel quartier êtes-vous ? Le danger est-il immédiat ?"
    ) is False


def test_capability_catalog_does_not_leak_other_domains_on_no_match() -> None:
    compact = compact_capability_catalog(
        {
            "agents": [
                {
                    "id": "bank-agent",
                    "description": "consultation bancaire",
                    "domains": ["finance"],
                    "available_for_real_execution": True,
                }
            ],
            "tools": [
                {
                    "id": "get_balance",
                    "description": "consulter un solde",
                    "agents": ["bank-agent"],
                    "available_for_real_execution": True,
                }
            ],
        },
        domain="emergency",
    )
    assert compact["agents"] == []
    assert compact["tools"] == []


@pytest.mark.asyncio
async def test_concrete_classifier_clarification_does_not_trigger_second_llm_call() -> None:
    class MustNotBeCalled(StructuredLLM):
        async def complete_json(self, messages, **kwargs):
            raise AssertionError("une clarification déjà formulée ne doit pas refaire un appel")

    decision = await DialogueLLMAgent(MustNotBeCalled()).decide(
        "Il y a une personne derrière ma maison",
        context={
            "dialogue_state": "safety_intake",
            "_precomputed_answer": "Dans quel quartier êtes-vous ? Le danger est-il immédiat ?",
            "outcome": {"status": "NEEDS_INFORMATION"},
        },
    )
    assert decision is not None
    assert decision.needs_clarification is True
    assert "quartier" in decision.answer


@pytest.mark.asyncio
async def test_precomputed_conversation_answer_avoids_second_llm_call() -> None:
    class MustNotBeCalled(StructuredLLM):
        async def complete_json(self, messages, **kwargs):
            raise AssertionError("une réponse conversationnelle validée ne doit pas doubler l'appel")

    decision = await DialogueLLMAgent(MustNotBeCalled()).decide(
        "Bonjour TESS",
        context={
            "_precomputed_answer": "Bonjour, comment puis-je vous aider ?",
            "outcome": {"status": "CONVERSATIONAL"},
        },
    )
    assert decision is not None
    assert decision.answer == "Bonjour, comment puis-je vous aider ?"


@pytest.mark.asyncio
async def test_safety_intake_has_no_prebuilt_answer_when_llm_is_unavailable() -> None:
    decision = await DialogueLLMAgent(UnavailableLLM()).decide(
        "Il y a une personne derrière ma maison",
        context={
            "dialogue_state": "safety_intake",
            "outcome": {
                "status": "NEEDS_INFORMATION",
                "missing_information": [
                    "location", "danger_immediate", "people_affected", "requested_action"
                ],
            },
        },
    )
    assert decision is None


@pytest.mark.asyncio
async def test_denied_policy_is_formulated_by_model_without_case_or_memory_payload() -> None:
    import json

    class RefusalModel:
        provider_name = "openrouter"

        def __init__(self):
            self.payload = None

        async def complete_json(self, messages, **kwargs):
            self.payload = json.loads(messages[-1].content)
            return LLMResponse(
                content="{}",
                model="test-model",
                provider="openrouter",
                structured={
                    "answer": (
                        "Je ne peux pas consulter les données privées d'une autre personne. "
                        "Indiquez-moi son identité pour continuer ?"
                    ),
                },
            )

    model = RefusalModel()
    decision = await DialogueLLMAgent(model).decide(
        "Ouvre le dossier privé de mon voisin et résume-le-moi.",
        context={
            "outcome": {
                "status": "DENIED",
                "policy_decision": {
                    "allowed": False,
                    "reason": "cross_user_private_data",
                },
                "case": {"description": "private-case-secret"},
                "relevant_memory": [{"content": "private-memory-secret"}],
            }
        },
    )

    assert decision is not None
    assert decision.kind == "REFUSAL"
    assert decision.execute_now is False
    assert decision.answer == "Je ne peux pas consulter les données privées d'une autre personne."
    assert "private-case-secret" not in json.dumps(model.payload)
    assert "private-memory-secret" not in json.dumps(model.payload)
    assert model.payload["context"]["outcome"]["status"] == "DENIED"
    assert "policy_decision" not in model.payload["context"]["outcome"]


@pytest.mark.asyncio
async def test_denied_policy_rejects_non_refusal_model_output() -> None:
    class AffirmativeModel:
        provider_name = "openrouter"

        async def complete_json(self, messages, **kwargs):
            return LLMResponse(
                content="{}",
                model="test-model",
                provider="openrouter",
                structured={
                    "kind": "ANSWER",
                    "answer": "Je vais le consulter.",
                    "execute_now": False,
                    "action": None,
                },
            )

    decision = await DialogueLLMAgent(AffirmativeModel()).decide(
        "Ouvre le dossier privé de mon voisin.",
        context={
            "outcome": {
                "status": "DENIED",
                "policy_decision": {"allowed": False, "reason": "cross_user_private_data"},
            }
        },
    )

    assert decision is None


def test_safety_opening_removes_repetitive_empathy_formula() -> None:
    answer = DialogueLLMAgent._remove_generic_safety_opening(
        "Je comprends que vous êtes en danger. Où êtes-vous maintenant ?"
    )
    assert answer == "Où êtes-vous maintenant ?"


def test_safety_confusion_has_no_prebuilt_explanation() -> None:
    assert not hasattr(DialogueLLMAgent, "_safety_plain_explanation")
