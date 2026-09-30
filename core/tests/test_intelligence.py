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
from core.intelligence.providers.heuristic import HeuristicLLMProvider
from core.memory.vector_store import InMemoryVectorStore, VectorDocument, create_vector_store
from core.types.common import RiskLevel


@pytest.fixture
def heuristic_settings() -> AISettings:
    return AISettings(ai_provider=AIProviderName.HEURISTIC, ai_api_key=None)


class TestProviderFactory:
    def test_fallback_without_api_key(self, heuristic_settings: AISettings) -> None:
        llm = create_llm_provider(heuristic_settings)
        assert isinstance(llm, HeuristicLLMProvider)
        caps = get_intelligence_capabilities(heuristic_settings)
        assert caps.fallback_mode is True
        assert caps.llm_available is False

    @pytest.mark.asyncio
    async def test_heuristic_llm_complete(self, heuristic_settings: AISettings) -> None:
        from core.intelligence.types import LLMMessage, LLMRole

        llm = create_llm_provider(heuristic_settings)
        response = await llm.complete_json(
            [LLMMessage(role=LLMRole.USER, content="Il y a un incendie")]
        )
        assert response.fallback is True
        assert response.structured is not None
        assert response.structured["intent_type"] == "report_emergency"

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
    async def test_enriches_fire_intent(self, heuristic_settings: AISettings) -> None:
        classifier = IntentClassifierLLM(llm=create_llm_provider(heuristic_settings))
        result = await classifier.classify("Il y a un incendie dans une maison")
        assert result.intent_type == "report_emergency"
        assert result.risk_level == RiskLevel.CRITICAL
        assert result.metadata.get("llm_enriched") is True


class TestReasoningAndPlanning:
    @pytest.mark.asyncio
    async def test_reasoning_emergency(self, heuristic_settings: AISettings) -> None:
        agent = ReasoningLLMAgent(llm=create_llm_provider(heuristic_settings))
        result = await agent.reason("Urgence incendie à Goma")
        assert result.steps
        assert "urgence" in result.conclusion.lower() or result.fallback

    @pytest.mark.asyncio
    async def test_planning_emergency(self, heuristic_settings: AISettings) -> None:
        agent = PlanningLLMAgent(llm=create_llm_provider(heuristic_settings))
        plan = await agent.build_plan(
            "Alerter les services",
            domain="emergency",
            priority="P0",
            available_agents=["location-agent", "emergency-agent"],
        )
        assert len(plan.steps) >= 3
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
