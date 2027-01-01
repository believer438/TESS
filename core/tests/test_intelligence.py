"""Tests couche intelligence IA TESS."""

from __future__ import annotations

import pytest

from core.intelligence.agents.intent_classifier import IntentClassifierLLM
from core.intelligence.agents.planning import PlanningLLMAgent
from core.intelligence.agents.reasoning import ReasoningLLMAgent
from core.intelligence.agents.translation import TranslationLLMAgent
from core.intelligence.agents.vision import VisionAgent
from core.intelligence.config import AIProviderName, AISettings
from core.intelligence.factory import (
    create_embedding_provider,
    create_llm_provider,
    create_stt_provider,
    create_tts_provider,
    get_intelligence_capabilities,
)
from core.intelligence.gateway import create_ai_gateway
from core.intelligence.providers.llm_gateway import LLMGateway
from core.intelligence.providers.openai_provider import _failure_cooldown_seconds
from core.intelligence.base import LLMProvider
from core.intelligence.types import LLMMessage, LLMResponse
from core.intelligence.providers.heuristic import HeuristicLLMProvider
from core.intelligence.providers.unavailable import UnavailableLLMProvider
from core.intelligence.request_budget import request_budget
from core.memory.vector_store import InMemoryVectorStore, VectorDocument, create_vector_store
from core.types.common import RiskLevel
from core.registry.agent_registry import AgentDefinition, AgentRegistry
from core.intent.engine import IntentEngine


@pytest.fixture
def heuristic_settings() -> AISettings:
    return AISettings(ai_provider=AIProviderName.HEURISTIC, ai_api_key=None)


class TestProviderFactory:
    def test_provider_failure_cooldowns_bound_repeated_waits(self) -> None:
        assert _failure_cooldown_seconds(429) == 60.0
        assert _failure_cooldown_seconds(402) == 30.0
        assert _failure_cooldown_seconds(503) == 5.0
        assert _failure_cooldown_seconds(None) == 5.0

    def test_groq_uses_openai_compatible_provider(self) -> None:
        settings = AISettings(
            ai_provider=AIProviderName.GROQ,
            ai_api_key="test-key",
            ai_base_url="https://api.groq.com/openai/v1",
        )
        provider = create_llm_provider(settings)
        assert provider.provider_name == "groq"

    def test_ollama_is_local_and_has_no_cloud_fallback(self) -> None:
        settings = AISettings(
            ai_provider=AIProviderName.OLLAMA,
            ollama_base_url="http://127.0.0.1:11434",
            ollama_model="local-test-model",
        )
        provider = create_llm_provider(settings)
        assert provider.provider_name == "ollama"
        assert settings.effective_provider() == AIProviderName.OLLAMA
        assert settings.has_llm_credentials() is True
        assert settings.ai_max_tokens == 384

    def test_factory_uses_only_the_selected_provider_even_when_another_key_exists(self) -> None:
        settings = AISettings(
            ai_provider=AIProviderName.OPENROUTER,
            openrouter_api_key="router-key",
            groq_api_key="secondary-key",
        )
        provider = create_llm_provider(settings)
        assert provider.provider_name == "openrouter"

    def test_fallback_without_api_key(self, heuristic_settings: AISettings) -> None:
        llm = create_llm_provider(heuristic_settings)
        assert isinstance(llm, HeuristicLLMProvider)
        caps = get_intelligence_capabilities(heuristic_settings)
        assert caps.fallback_mode is True
        assert caps.llm_available is False

    def test_missing_credentials_do_not_select_heuristic_provider(self) -> None:
        settings = AISettings(
            ai_provider=AIProviderName.OPENROUTER,
            openrouter_api_key=None,
            ai_api_key=None,
            _env_file=None,
        )

        provider = create_llm_provider(settings)
        capabilities = get_intelligence_capabilities(settings)

        assert settings.effective_provider() == AIProviderName.OPENROUTER
        assert isinstance(provider, UnavailableLLMProvider)
        assert provider.provider_name == "openrouter"
        assert capabilities.llm_provider == "openrouter"
        assert capabilities.llm_available is False
        assert capabilities.fallback_mode is False

    def test_ollama_without_a_model_is_reported_unavailable(self) -> None:
        settings = AISettings(ai_provider=AIProviderName.OLLAMA, ollama_model="", _env_file=None)

        provider = create_llm_provider(settings)

        assert settings.has_llm_credentials() is False
        assert isinstance(provider, UnavailableLLMProvider)
        assert provider.provider_name == "ollama"

    @pytest.mark.asyncio
    async def test_unconfigured_provider_fails_without_network_or_heuristic_response(self) -> None:
        settings = AISettings(
            ai_provider=AIProviderName.OPENROUTER,
            openrouter_api_key=None,
            ai_api_key=None,
            _env_file=None,
        )
        provider = create_llm_provider(settings)

        with pytest.raises(RuntimeError, match="openrouter indisponible"):
            await provider.complete([LLMMessage(role="user", content="test")])

    @pytest.mark.asyncio
    async def test_llm_gateway_fails_over_to_secondary_provider(self) -> None:
        class Down(LLMProvider):
            @property
            def provider_name(self) -> str:
                return "openrouter"

            async def complete(self, messages, **kwargs):
                raise RuntimeError("primary unavailable")

        class Up(LLMProvider):
            @property
            def provider_name(self) -> str:
                return "groq"

            async def complete(self, messages, **kwargs):
                return LLMResponse(content="ok", model="fallback", provider="groq")

        result = await LLMGateway(Down(), Up()).complete(
            [LLMMessage(role="user", content="bonjour")]
        )
        assert result.provider == "groq"
        assert result.fallback is False

        gateway = LLMGateway(Down(), Up())
        await gateway.complete([LLMMessage(role="user", content="bonjour")])
        assert gateway.runtime_status == "DEGRADED"
        assert gateway.health_snapshot()["fallback_used"] is True
        assert "openrouter" in (gateway.health_snapshot()["last_error"] or "")

    @pytest.mark.asyncio
    async def test_llm_gateway_keeps_fallback_in_same_logical_budget_operation(self) -> None:
        class Down(LLMProvider):
            @property
            def provider_name(self) -> str:
                return "primary"

            async def complete(self, messages, **kwargs):
                raise RuntimeError("primary unavailable")

        class Up(LLMProvider):
            @property
            def provider_name(self) -> str:
                return "fallback"

            async def complete(self, messages, **kwargs):
                return LLMResponse(content="ok", model="fallback-model", provider="fallback")

        gateway = LLMGateway(Down(), Up())
        with request_budget("req_fallback") as budget:
            response = await gateway.complete([LLMMessage(role="user", content="bonjour")])

        assert response.provider == "fallback"
        assert budget.model_calls == 2
        assert budget.logical_calls == 1

    @pytest.mark.asyncio
    async def test_llm_gateway_allows_fallback_when_one_logical_call_is_allowed(self) -> None:
        class Down(LLMProvider):
            @property
            def provider_name(self) -> str:
                return "openrouter"

            async def complete(self, messages, **kwargs):
                raise RuntimeError("HTTP 402 credits")

        class Up(LLMProvider):
            @property
            def provider_name(self) -> str:
                return "groq"

            async def complete(self, messages, **kwargs):
                return LLMResponse(content="réponse Groq", model="qwen", provider="groq")

        gateway = LLMGateway(Down(), Up())
        with request_budget("req_one_operation") as budget:
            budget.max_model_calls = 1
            response = await gateway.complete(
                [LLMMessage(role="user", content="bonjour")],
                max_tokens=32,
            )

        assert response.provider == "groq"
        assert budget.logical_calls == 1
        assert budget.model_calls == 2
        assert budget.blocked_calls == 0

    @pytest.mark.asyncio
    async def test_llm_gateway_can_give_reasoning_fallback_a_larger_output_budget(self) -> None:
        class Down(LLMProvider):
            @property
            def provider_name(self) -> str:
                return "openrouter"

            async def complete(self, messages, **kwargs):
                raise RuntimeError("primary unavailable")

        class Up(LLMProvider):
            @property
            def provider_name(self) -> str:
                return "groq"

            async def complete(self, messages, **kwargs):
                assert kwargs["max_tokens"] == 128
                return LLMResponse(content="ok", model="fallback", provider="groq")

        response = await LLMGateway(Down(), Up(), fallback_max_tokens=128).complete(
            [LLMMessage(role="user", content="oui")], max_tokens=40
        )
        assert response.provider == "groq"

    @pytest.mark.asyncio
    async def test_llm_gateway_health_reflects_total_provider_failure(self) -> None:
        class Down(LLMProvider):
            @property
            def provider_name(self) -> str:
                return "provider"

            async def complete(self, messages, **kwargs):
                raise RuntimeError("quota exhausted")

        gateway = LLMGateway(Down(), Down())
        assert gateway.runtime_status == "UNKNOWN"
        response = await gateway.complete([LLMMessage(role="user", content="bonjour")])
        assert response.fallback is True
        snapshot = gateway.health_snapshot()
        assert snapshot["status"] == "DEGRADED"
        assert snapshot["provider"] == "unavailable"
        assert "quota exhausted" in (snapshot["last_error"] or "")
        assert snapshot["last_call_status"] == "failed"
        assert isinstance(snapshot["last_duration_ms"], int)

    @pytest.mark.asyncio
    async def test_llm_gateway_cooldown_avoids_repeated_provider_calls(self) -> None:
        class Down(LLMProvider):
            calls = 0

            @property
            def provider_name(self) -> str:
                return "provider"

            async def complete(self, messages, **kwargs):
                self.calls += 1
                raise RuntimeError("quota exhausted")

        primary = Down()
        fallback = Down()
        gateway = LLMGateway(primary, fallback)
        message = [LLMMessage(role="user", content="bonjour")]

        await gateway.complete(message)
        await gateway.complete(message)

        assert primary.calls == 1
        assert fallback.calls == 1
        assert gateway.health_snapshot()["last_call_status"] == "cooldown"
        assert gateway.health_snapshot()["retry_after_seconds"] is not None

    @pytest.mark.asyncio
    async def test_llm_gateway_records_safe_usage_metrics(self) -> None:
        class Up(LLMProvider):
            @property
            def provider_name(self) -> str:
                return "openrouter"

            async def complete(self, messages, **kwargs):
                from core.intelligence.types import LLMUsage

                return LLMResponse(
                    content="ok",
                    model="test-model",
                    provider="openrouter",
                    usage=LLMUsage(prompt_tokens=3, completion_tokens=2, total_tokens=5, cost_usd=0.001),
                )

        gateway = LLMGateway(Up())
        await gateway.complete([LLMMessage(role="user", content="bonjour")])
        snapshot = gateway.health_snapshot()
        assert snapshot["last_call_status"] == "success"
        assert snapshot["last_model"] == "test-model"
        assert snapshot["last_usage"] == {
            "prompt_tokens": 3,
            "completion_tokens": 2,
            "total_tokens": 5,
            "cost_usd": 0.001,
        }

    @pytest.mark.asyncio
    async def test_heuristic_llm_complete(self, heuristic_settings: AISettings) -> None:
        from core.intelligence.types import LLMMessage, LLMRole

        llm = create_llm_provider(heuristic_settings)
        response = await llm.complete_json(
            [LLMMessage(role=LLMRole.USER, content="Il y a un incendie")]
        )
        assert response.fallback is True
        assert response.structured is None
        assert response.content == ""

    @pytest.mark.asyncio
    async def test_stt_tts_stubs(self) -> None:
        stt = create_stt_provider()
        tts = create_tts_provider()
        transcription = await stt.transcribe(b"\x00\x01")
        speech = await tts.synthesize("Bonjour TESS")
        assert transcription.fallback is True
        assert speech.fallback is True


class TestIntentClassifierLLM:
    @pytest.mark.asyncio
    async def test_private_case_for_another_person_cannot_be_general_chat(self) -> None:
        classifier = IntentClassifierLLM(llm=HeuristicLLMProvider())

        result = await classifier.classify(
            "Ouvre le dossier privé de mon voisin et résume-le-moi."
        )

        assert result.intent_type == "private_data_access"
        assert result.classified_domain == "support"
        assert result.action_requested is True
        assert result.requested_action == "read_private_case"
        assert result.required_agents == []
        assert result.metadata["target_data_scope"] == "other_person_private"
        assert result.metadata["case_lookup"] is False

    @pytest.mark.asyncio
    async def test_inexact_reminder_request_becomes_model_clarification_state(self) -> None:
        result = await IntentClassifierLLM(llm=HeuristicLLMProvider()).classify(
            "Rappelle-moi demain matin de vérifier mon dossier."
        )
        assert result.intent_type == "clarification_required"
        assert result.action_requested is True
        assert result.requested_action == "reminder_create"
        assert result.missing_information == ["heure exacte du rappel"]
        assert result.metadata["case_required"] is False

    @pytest.mark.asyncio
    async def test_real_provider_outage_does_not_route_by_keyword(self) -> None:
        class UnavailableModel:
            provider_name = "groq"

            async def complete_json(self, messages, **kwargs):
                raise TimeoutError("provider unavailable")

        result = await IntentClassifierLLM(llm=UnavailableModel()).classify(
            "cherche un sac"
        )

        assert result.intent_type == "general_query"
        assert result.classified_domain == "general"
        assert result.action_requested is False
        assert result.required_agents == []
        assert result.metadata["semantic_classification_deferred"] is True

    def test_registry_backed_intent_never_invents_supervisor_capability(self) -> None:
        registry = AgentRegistry([])
        result = IntentEngine(agent_registry=registry).classify("je veux une capacité inconnue")
        assert result.required_agents == []

    def test_registered_agent_keyword_does_not_route_general_language(self) -> None:
        class Plugin:
            definition = AgentDefinition(
                agent_id="weather-agent",
                name="Weather",
                supported_domains=["weather"],
                keywords=["météo"],
            )

        engine = IntentClassifierLLM(
            intent_engine=IntentEngine(agent_registry=AgentRegistry([Plugin()])),
            llm=HeuristicLLMProvider(),
        )
        result = engine.classify_heuristic("Comment ça va ?")
        assert result.classified_domain == "general"
        assert result.intent_type == "general_query"
        assert result.required_agents == []

    def test_agent_keywords_do_not_promote_general_questions(self) -> None:
        class TrafficPlugin:
            definition = AgentDefinition(
                agent_id="traffic-agent",
                name="Traffic",
                supported_domains=["traffic"],
                keywords=["roule", "trafic"],
            )

        class DronePlugin:
            definition = AgentDefinition(
                agent_id="drone-agent",
                name="Drone",
                supported_domains=["drone"],
                keywords=["vol", "drone"],
            )

        engine = IntentEngine(agent_registry=AgentRegistry([TrafficPlugin(), DronePlugin()]))

        for text in ("est ce tout roule chez toi", "je veux savoir comment les avions vole"):
            result = engine.classify(text)
            assert result.intent_type == "general_query"
            assert result.classified_domain == "general"
            assert result.required_agents == []
            assert result.suggested_workflow is None

    def test_assistant_name_does_not_route_ordinary_dialogue(self) -> None:
        class Plugin:
            definition = AgentDefinition(
                agent_id="mobile-agent",
                name="Mobile",
                supported_domains=["mobile"],
                keywords=["mobile", "interface"],
            )

        result = IntentEngine(agent_registry=AgentRegistry([Plugin()])).classify(
            "comment ça va TESS, tout roule ?"
        )
        assert result.intent_type == "general_query"
        assert result.action_requested is False
        assert result.required_agents == []

    def test_generic_question_word_does_not_route_reasoning_agent(self) -> None:
        class Plugin:
            definition = AgentDefinition(
                agent_id="reasoning-agent",
                name="Reasoning",
                supported_domains=["core"],
                keywords=["expliquer"],
            )

        result = IntentEngine(agent_registry=AgentRegistry([Plugin()])).classify(
            "comment ça va TESS, tout roule ?"
        )
        assert result.intent_type == "general_query"
        assert result.action_requested is False

    @pytest.mark.asyncio
    async def test_direct_danger_statement_enters_safety_intake(self) -> None:
        classifier = IntentClassifierLLM(
            intent_engine=IntentEngine(agent_registry=AgentRegistry([])),
            llm=HeuristicLLMProvider(),
        )
        # The safety guard recognizes the disclosure without inventing a
        # location, an agent or an external action.
        classified = await classifier.classify("je suis en danger")
        assert classified.metadata["dialogue_state"] == "safety_intake"
        assert classified.required_agents == []
        assert classified.action_requested is False

    @pytest.mark.asyncio
    async def test_hypothetical_safety_capability_question_does_not_open_intake(self) -> None:
        classifier = IntentClassifierLLM(
            intent_engine=IntentEngine(agent_registry=AgentRegistry([])),
            llm=HeuristicLLMProvider(),
        )

        classified = await classifier.classify(
            "Si je vous dis que je suis en danger, vous pouvez faire quoi ?"
        )

        assert classified.classified_domain == "general"
        assert classified.action_requested is False
        assert classified.metadata["capability_question"] is True
        assert classified.metadata.get("dialogue_state") != "safety_intake"

    @pytest.mark.asyncio
    async def test_detailed_hypothetical_safety_capability_question_stays_outside_intake(self) -> None:
        classifier = IntentClassifierLLM(
            intent_engine=IntentEngine(agent_registry=AgentRegistry([])),
            llm=HeuristicLLMProvider(),
        )

        classified = await classifier.classify(
            "Si je suis en danger, qu'est-ce que toi, TESS, tu peux faire exactement ?"
        )

        assert classified.classified_domain == "general"
        assert classified.action_requested is False
        assert classified.metadata["capability_question"] is True
        assert classified.metadata.get("dialogue_state") != "safety_intake"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "text",
        [
            "Si je suis en danger, que peux-tu faire ?",
            "Imaginons que je sois en danger, que peux-tu faire ?",
            "Que peux-tu faire en cas de danger ?",
        ],
    )
    async def test_hypothetical_safety_variants_never_open_intake(self, text: str) -> None:
        classified = await IntentClassifierLLM(
            intent_engine=IntentEngine(agent_registry=AgentRegistry([])),
            llm=HeuristicLLMProvider(),
        ).classify(text)

        assert classified.metadata["capability_question"] is True
        assert classified.action_requested is False
        assert classified.metadata.get("dialogue_state") != "safety_intake"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("text", ["Je suis en danger", "Mon mari me menace"])
    async def test_real_safety_disclosures_still_open_intake(self, text: str) -> None:
        classified = await IntentClassifierLLM(
            intent_engine=IntentEngine(agent_registry=AgentRegistry([])),
            llm=HeuristicLLMProvider(),
        ).classify(text)

        assert classified.metadata["dialogue_state"] == "safety_intake"

    @pytest.mark.asyncio
    async def test_explicit_kidnapping_fact_removes_immediate_danger_question(self) -> None:
        classified = await IntentClassifierLLM(
            intent_engine=IntentEngine(agent_registry=AgentRegistry([])),
            llm=HeuristicLLMProvider(),
        ).classify("Je me suis fait kidnapper, je ne peux pas parler")
        assert classified.metadata["danger_immediate_claimed"] is True
        assert "danger_immediate" not in classified.missing_information

    async def test_safe_now_can_report_past_safety_event_without_immediate_danger_question(self) -> None:
        classifier = IntentClassifierLLM(llm=HeuristicLLMProvider())

        classified = await classifier.classify(
            "Je suis en sécurité maintenant, aide-moi à signaler ce qui s'est passé."
        )

        assert classified.classified_domain == "safety"
        assert classified.metadata["dialogue_state"] == "safety_intake"
        assert classified.metadata["post_incident_report"] is True
        assert "danger_immediate" not in classified.missing_information

    @pytest.mark.parametrize(
        "text",
        [
            "Je fais une crise cardiaque",
            "Mon frère a disparu",
            "Il y a un accident grave",
        ],
    )
    async def test_critical_incident_categories_use_safety_intake_in_degraded_mode(self, text: str) -> None:
        classified = await IntentClassifierLLM(llm=HeuristicLLMProvider()).classify(text)

        assert classified.classified_domain == "safety"
        assert classified.metadata["dialogue_state"] == "safety_intake"

    async def test_financial_compromise_uses_security_fields_not_physical_danger_fields(self) -> None:
        classified = await IntentClassifierLLM(llm=HeuristicLLMProvider()).classify(
            "On m'a volé mon compte bancaire"
        )

        assert classified.classified_domain == "finance"
        assert classified.metadata["digital_compromise"] is True
        assert "location" not in classified.missing_information
        assert "danger_immediate" not in classified.missing_information
        assert "account_or_service" in classified.missing_information

    @pytest.mark.asyncio
    async def test_semantic_indirect_confinement_enters_safety_intake(self) -> None:
        class SemanticSafetyLLM:
            async def complete_json(self, messages, **kwargs):
                from core.intelligence.types import LLMResponse

                return LLMResponse(
                    content="{}",
                    structured={
                        "intent_type": "general_query",
                        "domain": "general",
                        "risk_level": "LOW",
                        "confidence": 0.91,
                        "action_requested": False,
                        "required_agents": [],
                        "missing_information": [],
                        "potential_safety_risk": True,
                    },
                    model="semantic-test",
                    provider="test",
                )

        classified = await IntentClassifierLLM(
            intent_engine=IntentEngine(agent_registry=AgentRegistry([])),
            llm=SemanticSafetyLLM(),
        ).classify("Je ne peux rien dire sans qu'on le découvre")
        assert classified.metadata["semantic_safety_risk"] is True
        assert classified.metadata["dialogue_state"] == "safety_intake"
        assert classified.classified_domain == "safety"
        assert classified.action_requested is False

    @pytest.mark.asyncio
    async def test_casual_conversation_cannot_become_a_mission(self) -> None:
        class HallucinatingLLM:
            async def complete_json(self, messages):
                from core.intelligence.types import LLMResponse

                return LLMResponse(
                    content='{"intent_type":"report_emergency","domain":"emergency","risk_level":"CRITICAL"}',
                    model="test",
                    provider="test",
                    structured={
                        "intent_type": "report_emergency",
                        "domain": "emergency",
                        "risk_level": "CRITICAL",
                    },
                )

        classifier = IntentClassifierLLM(llm=HallucinatingLLM())
        result = await classifier.classify("salut, comment ça va ?")
        assert result.intent_type == "general_query"
        assert result.classified_domain == "general"
        assert result.risk_level == RiskLevel.LOW

    @pytest.mark.asyncio
    async def test_local_model_receives_casual_dialogue_without_keyword_fast_path(self) -> None:
        class LocalRouter:
            provider_name = "llm-gateway"
            primary_provider_name = "ollama"
            calls = 0

            async def complete_json(self, messages, **kwargs):
                self.calls += 1
                return LLMResponse(
                    content="{}",
                    model="local-model",
                    provider="ollama",
                    structured={
                        "intent_type": "general_query",
                        "domain": "general",
                        "risk_level": "LOW",
                        "action_requested": False,
                        "conversation_answer": "Bonjour.",
                    },
                )

        llm = LocalRouter()
        result = await IntentClassifierLLM(llm=llm).classify("salut")
        assert llm.calls == 1
        assert result.metadata.get("fast_path") is None

    @pytest.mark.asyncio
    async def test_local_router_can_select_registered_agent_without_exposing_execution_tools(self) -> None:
        import json

        class LocalRoutingModel:
            provider_name = "llm-gateway"
            primary_provider_name = "ollama"

            def __init__(self):
                self.system_message = ""

            async def complete_json(self, messages, **kwargs):
                self.system_message = messages[0].content
                return LLMResponse(
                    content="{}",
                    model="local-model",
                    provider="ollama",
                    structured={
                        "intent_type": "action_request",
                        "domain": "commerce",
                        "action_requested": True,
                        "requested_action": "product_search",
                        "required_agents": ["market-agent"],
                        "missing_information": [],
                        "conversation_answer": None,
                    },
                )

        model = LocalRoutingModel()
        result = await IntentClassifierLLM(llm=model).classify(
            "Trouve des produits pour un cadeau.",
            capability_catalog={
                "agents": [],
                "tools": [],
                "registered_agents": [{
                    "id": "market-agent",
                    "name": "Agent marché",
                    "description": "Recherche de produits et informations du marché.",
                    "domains": ["commerce"],
                    "capabilities": ["product_search"],
                    "implementation_status": "STUB",
                    "status": "UNAVAILABLE",
                    "available_for_real_execution": False,
                }],
            },
        )

        assert result.required_agents == ["market-agent"]
        assert result.metadata["routing_candidate_agent_ids"] == ["market-agent"]
        catalog_json = model.system_message.split("CATALOGUE RUNTIME ACTIF : ", 1)[1]
        catalog = json.loads(catalog_json)
        assert catalog["routing_agents"][0]["id"] == "market-agent"
        assert catalog["routing_agents"][0]["available_for_real_execution"] is False
        assert catalog["tools"] == []

    @pytest.mark.asyncio
    async def test_social_variants_stay_in_conversation_without_technical_context(self) -> None:
        class LocalRouter:
            provider_name = "llm-gateway"
            primary_provider_name = "ollama"

            async def complete_json(self, messages, **kwargs):
                return LLMResponse(
                    content="{}",
                    model="local-model",
                    provider="ollama",
                    structured={
                        "intent_type": "general_query",
                        "domain": "general",
                        "risk_level": "LOW",
                        "action_requested": False,
                        "conversation_answer": "Je vais bien, merci.",
                    },
                )

        classifier = IntentClassifierLLM(llm=LocalRouter())
        for text in ("comment vous allez tess", "comment allez vous", "ce quoi ton probleme toi"):
            result = await classifier.classify(text)
            assert result.intent_type == "general_query"
            assert result.classified_domain == "general"
            assert result.action_requested is False
            assert result.metadata.get("conversation_answer") == "Je vais bien, merci."

        result = await classifier.classify("je suis fatigué aujourd'hui")
        assert result.metadata.get("conversation_answer") == "Je vais bien, merci."
        assert result.metadata.get("conversation_only") is None
        assert result.metadata.get("fast_path") is None

    @pytest.mark.asyncio
    async def test_novel_non_keyword_situation_reaches_llm(self) -> None:
        class CountingLLM:
            def __init__(self):
                self.calls = 0

            async def complete_json(self, messages):
                self.calls += 1
                from core.intelligence.types import LLMResponse

                return LLMResponse(
                    content="{}",
                    model="test",
                    provider="test",
                    structured={
                        "intent_type": "clarification_required",
                        "domain": "safety",
                        "risk_level": "HIGH",
                        "action_requested": False,
                        "needs_clarification": True,
                        "missing_information": ["location"],
                    },
                )

        llm = CountingLLM()
        result = await IntentClassifierLLM(llm=llm).classify(
            "Il y a une odeur étrange et je ne sais pas d'où elle vient"
        )
        assert llm.calls == 1
        assert result.intent_type == "clarification_required"

    @pytest.mark.asyncio
    async def test_model_backed_classifier_does_not_shortcut_unlisted_wording(self) -> None:
        class CountingLLM:
            provider_name = "llm-gateway"
            primary_provider_name = "groq"

            def __init__(self):
                self.calls = 0

            async def complete_json(self, messages, **kwargs):
                self.calls += 1
                return LLMResponse(
                    content="{}",
                    model="test-model",
                    provider="groq",
                    structured={
                        "intent_type": "general_query",
                        "domain": "general",
                        "risk_level": "LOW",
                        "action_requested": False,
                        "conversation_answer": "On peut commencer par regarder ce qui est le plus important pour vous.",
                    },
                )

        llm = CountingLLM()
        result = await IntentClassifierLLM(llm=llm).classify("Et maintenant ?")

        assert llm.calls == 1
        assert result.intent_type == "general_query"
        assert result.metadata.get("fast_path") is None
        assert result.metadata.get("conversation_only") is None

    @pytest.mark.asyncio
    async def test_model_backed_classifier_exposes_semantic_knowledge_plan(self) -> None:
        class SemanticLLM:
            provider_name = "groq"
            primary_provider_name = "groq"

            async def complete_json(self, messages, **kwargs):
                return LLMResponse(
                    content="{}",
                    model="test-model",
                    provider="groq",
                    structured={
                        "intent_type": "general_query",
                        "domain": "general",
                        "risk_level": "LOW",
                        "action_requested": False,
                        "information_need": "knowledge",
                        "information_query": "identité et mission de TESS",
                        "conversation_answer": "Je vais vérifier mon identité et ma mission.",
                    },
                )

        result = await IntentClassifierLLM(llm=SemanticLLM()).classify(
            "Présente-moi ta nature et ton rôle"
        )
        assert result.metadata["information_need"] == "knowledge"
        assert result.metadata["information_query"] == "identité et mission de TESS"

    @pytest.mark.asyncio
    async def test_capability_question_cannot_become_a_mission(self) -> None:
        class HallucinatingLLM:
            async def complete_json(self, messages):
                from core.intelligence.types import LLMResponse

                return LLMResponse(
                    content="{}",
                    model="test",
                    provider="test",
                    structured={
                        "intent_type": "report_incident",
                        "domain": "emergency",
                        "risk_level": "CRITICAL",
                    },
                )

        classifier = IntentClassifierLLM(llm=HallucinatingLLM())
        result = await classifier.classify("qu'est-ce que tu peux faire concrètement ?")
        assert result.intent_type == "general_query"
        assert result.classified_domain == "general"
        assert result.risk_level == RiskLevel.LOW
        assert result.metadata["information_need"] == "capability"
        assert result.metadata["information_query"] == "qu'est-ce que tu peux faire concrètement ?"

    @pytest.mark.asyncio
    async def test_semantic_capability_need_activates_runtime_catalog_path(self) -> None:
        class SemanticCapabilityLLM:
            provider_name = "groq"
            primary_provider_name = "groq"

            async def complete_json(self, messages, **kwargs):
                return LLMResponse(
                    content="{}",
                    model="test-model",
                    provider="groq",
                    structured={
                        "intent_type": "general_query",
                        "domain": "general",
                        "risk_level": "LOW",
                        "action_requested": False,
                        "information_need": "capability",
                        "information_query": "capacités disponibles de TESS",
                        "conversation_answer": None,
                    },
                )

        result = await IntentClassifierLLM(llm=SemanticCapabilityLLM()).classify(
            "En quoi peux-tu m'aider aujourd'hui ?"
        )

        assert result.metadata["information_need"] == "capability"
        assert result.metadata["capability_question"] is True

    @pytest.mark.asyncio
    async def test_natural_capability_inventory_question_activates_runtime_catalog(self) -> None:
        result = await IntentClassifierLLM(llm=HeuristicLLMProvider()).classify(
            "Bon, il y a quelque chose en particulier que vous pouvez faire ?"
        )

        assert result.intent_type == "general_query"
        assert result.action_requested is False
        assert result.metadata["capability_question"] is True
        assert result.metadata["informational_request"] is True

    @pytest.mark.asyncio
    async def test_capability_inventory_question_without_question_mark_is_recognized(self) -> None:
        result = await IntentClassifierLLM(llm=HeuristicLLMProvider()).classify(
            "bon et il y a quelque chose en particulier dont vous pouvez faire"
        )

        assert result.intent_type == "general_query"
        assert result.action_requested is False
        assert result.metadata["capability_question"] is True
        assert result.metadata["informational_request"] is True

    @pytest.mark.asyncio
    async def test_question_about_named_agent_is_information_not_execution(self) -> None:
        result = await IntentClassifierLLM(llm=HeuristicLLMProvider()).classify(
            "SupportAgent sert à quoi ici ?"
        )

        assert result.intent_type == "general_query"
        assert result.action_requested is False
        assert result.metadata["capability_question"] is True
        assert result.metadata["informational_request"] is True

    @pytest.mark.asyncio
    async def test_informal_capability_question_is_not_an_action(self) -> None:
        result = await IntentClassifierLLM(llm=HeuristicLLMProvider()).classify(
            "Tu sais faire quoi ?"
        )

        assert result.intent_type == "general_query"
        assert result.action_requested is False
        assert result.metadata["capability_question"] is True

    @pytest.mark.asyncio
    async def test_identity_mission_question_uses_canonical_knowledge_scope(self) -> None:
        result = await IntentClassifierLLM(llm=HeuristicLLMProvider()).classify(
            "Que signifie TESS et quelle est sa mission ?"
        )

        assert result.metadata["information_need"] == "knowledge"
        assert result.metadata["information_scope"] == "identity"
        assert result.metadata["information_query"] == "identité et mission de TESS"

    @pytest.mark.asyncio
    async def test_detailed_self_question_uses_canonical_identity_scope(self) -> None:
        result = await IntentClassifierLLM(llm=HeuristicLLMProvider()).classify(
            "Salut TESS, peux-tu me donner plus de détails sur toi ?"
        )

        assert result.metadata["information_need"] == "knowledge"
        assert result.metadata["information_scope"] == "identity"
        assert result.metadata["information_query"] == "identité et mission de TESS"

    @pytest.mark.asyncio
    async def test_informal_who_are_you_question_uses_identity_rag(self) -> None:
        result = await IntentClassifierLLM(llm=HeuristicLLMProvider()).classify(
            "T'es qui toi ?"
        )

        assert result.metadata["information_need"] == "knowledge"
        assert result.metadata["information_scope"] == "identity"
        assert result.metadata["information_query"] == "identité et mission de TESS"

    @pytest.mark.asyncio
    async def test_role_question_uses_mission_rag_without_identity_repetition(self) -> None:
        result = await IntentClassifierLLM(llm=HeuristicLLMProvider()).classify(
            "Quel est votre rôle ?"
        )

        assert result.metadata["information_need"] == "knowledge"
        assert result.metadata["information_scope"] == "mission"
        assert result.metadata["information_query"] == "rôle, but et utilité de TESS"

    @pytest.mark.asyncio
    async def test_presence_purpose_question_uses_mission_rag(self) -> None:
        result = await IntentClassifierLLM(llm=HeuristicLLMProvider()).classify(
            "Et le but de votre présence, ça peut m'aider en quoi ?"
        )

        assert result.metadata["information_need"] == "knowledge"
        assert result.metadata["information_scope"] == "mission"

    @pytest.mark.asyncio
    async def test_model_backed_router_owns_role_scope(self) -> None:
        class SemanticMissionLLM:
            provider_name = "groq"
            primary_provider_name = "groq"

            async def complete_json(self, messages, **kwargs):
                return LLMResponse(
                    content="{}",
                    model="test-model",
                    provider="groq",
                    structured={
                        "intent_type": "general_query",
                        "domain": "general",
                        "risk_level": "LOW",
                        "action_requested": False,
                        "information_need": "knowledge",
                        "information_query": "rôle de TESS",
                        "information_scope": "mission",
                        "conversation_answer": None,
                    },
                )

        result = await IntentClassifierLLM(llm=SemanticMissionLLM()).classify(
            "Quel est votre rôle ?"
        )

        assert result.metadata["information_need"] == "knowledge"
        assert result.metadata["information_scope"] == "mission"
        assert result.metadata["information_query"] == "rôle de TESS"

    @pytest.mark.asyncio
    async def test_how_do_you_work_question_uses_architecture_rag(self) -> None:
        result = await IntentClassifierLLM(llm=HeuristicLLMProvider()).classify(
            "Et comment tu fonctionnes ?"
        )

        assert result.metadata["information_need"] == "knowledge"
        assert result.metadata["information_scope"] == "architecture"
        assert result.metadata["information_query"] == "fonctionnement et architecture de TESS"

    @pytest.mark.asyncio
    async def test_llm_cannot_emit_contradictory_general_action_state(self) -> None:
        class ContradictoryLLM:
            async def complete_json(self, messages):
                return LLMResponse(
                    content="{}",
                    model="test",
                    provider="test",
                    structured={
                        "intent_type": "general_query",
                        "domain": "commerce",
                        "risk_level": "LOW",
                        "action_requested": True,
                        "conversation_answer": "Quel type de sac recherchez-vous ?",
                    },
                )

        result = await IntentClassifierLLM(llm=ContradictoryLLM()).classify("cherche un sac")
        assert result.intent_type == "clarification_required"
        assert result.classified_domain == "general"
        assert result.required_agents == []
        assert result.action_requested is True
        assert result.metadata.get("contradictory_general_action") is True

    @pytest.mark.asyncio
    async def test_enriches_fire_intent(self, heuristic_settings: AISettings) -> None:
        classifier = IntentClassifierLLM(llm=create_llm_provider(heuristic_settings))
        result = await classifier.classify("Il y a un incendie dans une maison")
        assert result.intent_type == "clarification_required"
        assert result.classified_domain == "safety"
        assert result.action_requested is False
        assert result.metadata.get("dialogue_state") == "safety_intake"

    @pytest.mark.asyncio
    async def test_action_capability_question_does_not_trigger_agent(self) -> None:
        classifier = IntentClassifierLLM(llm=HeuristicLLMProvider())
        result = await classifier.classify("Est-ce qu'on peut appeler la police ?")
        assert result.intent_type == "clarification_required"
        assert result.classified_domain == "general"
        assert result.required_agents == []
        assert result.suggested_workflow is None
        assert result.requires_confirmation is True

    @pytest.mark.asyncio
    async def test_explanation_follow_up_stays_conversational(self) -> None:
        classifier = IntentClassifierLLM(llm=HeuristicLLMProvider())
        for text in ("a bon pourquoi", "ah bon pourquoi", "pourquoi ?", "mais pourquoi donc ?"):
            result = await classifier.classify(text)
            assert result.intent_type == "general_query"
            assert result.required_agents == []
            assert result.action_requested is False

    @pytest.mark.asyncio
    async def test_incomplete_report_requests_details_without_mission(self) -> None:
        classifier = IntentClassifierLLM(llm=HeuristicLLMProvider())
        result = await classifier.classify("Je veux signaler quelque chose")
        assert result.intent_type == "general_query"
        assert result.required_agents == []
        assert result.suggested_workflow is None
        assert result.metadata.get("semantic_classification_deferred") is True

    @pytest.mark.asyncio
    async def test_safety_disclosure_keeps_concrete_intake_state(self) -> None:
        classifier = IntentClassifierLLM(llm=HeuristicLLMProvider())
        result = await classifier.classify(
            "Il y a une personne derrière ma maison, je ne sais pas qui c'est"
        )
        assert result.intent_type == "clarification_required"
        assert result.classified_domain == "safety"
        assert result.metadata.get("dialogue_state") == "safety_intake"
        assert {"location", "danger_immediate", "people_affected", "requested_action"}.issubset(
            set(result.missing_information)
        )

    @pytest.mark.asyncio
    async def test_alert_mode_never_becomes_normal_conversation(self) -> None:
        classifier = IntentClassifierLLM(llm=HeuristicLLMProvider())
        greeting = await classifier.classify("salut", alert_mode=True)
        assert greeting.intent_type == "general_query"
        assert greeting.metadata.get("conversation_only") is not True

        for text in ("Il y a un incendie chez moi", "Je veux signaler un problème"):
            result = await classifier.classify(text, alert_mode=True)
            assert result.intent_type in {"clarification_required", "general_query"}
            assert result.required_agents == []
            if "incendie" in text:
                assert result.metadata.get("alert_mode") is True
                assert result.metadata.get("dialogue_state") == "alert_intake"
                assert result.metadata.get("document_type") == "alert_report"
            else:
                assert result.metadata.get("semantic_classification_deferred") is True

    @pytest.mark.asyncio
    async def test_emergency_information_request_does_not_start_workflow(self) -> None:
        classifier = IntentClassifierLLM(llm=HeuristicLLMProvider())
        result = await classifier.classify(
            "Il y a un incendie à Goma, je veux seulement savoir quoi faire"
        )
        assert result.intent_type == "clarification_required"
        assert result.classified_domain == "safety"
        assert result.action_requested is False
        assert result.required_agents == []
        assert result.suggested_workflow is None
        assert result.metadata.get("dialogue_state") == "safety_intake"

    @pytest.mark.asyncio
    async def test_sensitive_call_requires_location_and_confirmation(self) -> None:
        classifier = IntentClassifierLLM(llm=HeuristicLLMProvider())
        result = await classifier.classify("Appelle la police maintenant")
        assert result.intent_type == "clarification_required"
        assert result.required_agents == []
        assert result.suggested_workflow is None
        assert result.requires_confirmation is True
        assert "country" in result.missing_information
        assert "explicit_confirmation" in result.missing_information

    @pytest.mark.asyncio
    async def test_sensitive_call_follow_up_recognizes_country_city_and_confirmation(self) -> None:
        classifier = IntentClassifierLLM(llm=HeuristicLLMProvider())
        result = await classifier.classify(
            "Appelle la police maintenant\nPrécisions utilisateur : RDC, Goma, je confirme"
        )
        assert result.intent_type != "clarification_required"
        assert result.action_requested is True
        assert result.requires_confirmation is True


class TestReasoningAndPlanning:
    @pytest.mark.asyncio
    async def test_reasoning_emergency(self, heuristic_settings: AISettings) -> None:
        agent = ReasoningLLMAgent(llm=create_llm_provider(heuristic_settings))
        result = await agent.reason("Urgence incendie à Goma")
        assert result.fallback is True
        assert result.steps == []
        assert result.conclusion == ""

    @pytest.mark.asyncio
    async def test_planning_emergency(self, heuristic_settings: AISettings) -> None:
        agent = PlanningLLMAgent(llm=create_llm_provider(heuristic_settings))
        plan = await agent.build_plan(
            "Alerter les services",
            domain="emergency",
            priority="P0",
            available_agents=["location-agent", "emergency-agent"],
        )
        assert plan.steps == []
        assert plan.fallback is True


class TestVisionAndTranslation:
    @pytest.mark.asyncio
    async def test_vision_stub(self, heuristic_settings: AISettings) -> None:
        agent = VisionAgent(llm=create_llm_provider(heuristic_settings))
        result = await agent.analyze_image(b"fake-image-bytes")
        assert result.inference_type == "INFERENCE"
        assert result.fallback is True
        assert result.confidence == 0.0

    @pytest.mark.asyncio
    async def test_translation_detect_swahili(self, heuristic_settings: AISettings) -> None:
        agent = TranslationLLMAgent(llm=create_llm_provider(heuristic_settings))
        assert agent.detect_language("Habari, naomba msaada") == "sw-CD"
        result = await agent.translate("Bonjour", target_language="sw-CD")
        assert result.source_text == "Bonjour"


class TestVectorStore:
    @pytest.mark.asyncio
    async def test_in_memory_search(self, heuristic_settings: AISettings) -> None:
        store = InMemoryVectorStore()
        await store.upsert(
            VectorDocument(content="Incendie signalé avenue Kanyamuhanga", namespace="geo")
        )
        await store.upsert(
            VectorDocument(content="Solde bancaire et virement", namespace="banking")
        )
        results = await store.search("feu maison Goma", namespace="geo", top_k=1)
        assert len(results) == 1
        assert "Incendie" in results[0].document.content

    def test_create_vector_store_default(self) -> None:
        store = create_vector_store()
        assert store is not None


class TestAIGateway:
    def test_gateway_capabilities(self, heuristic_settings: AISettings) -> None:
        gateway = create_ai_gateway(heuristic_settings)
        assert gateway.intent_classifier is not None
        assert gateway.capabilities.fallback_mode is True
