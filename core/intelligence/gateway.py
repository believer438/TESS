"""AI Gateway TESS — point d'entrée unique pour agents et orchestrateur."""

from __future__ import annotations

from core.intelligence.agents.intent_classifier import IntentClassifierLLM
from core.intelligence.agents.planning import PlanningLLMAgent
from core.intelligence.agents.reasoning import ReasoningLLMAgent
from core.intelligence.agents.translation import TranslationLLMAgent
from core.intelligence.agents.vision import VisionAgent
from core.intelligence.base import EmbeddingProvider, IntelligenceCapabilities, LLMProvider, RerankerProvider
from core.intelligence.config import AISettings, get_ai_settings
from core.intelligence.factory import (
    create_embedding_provider,
    create_llm_provider,
    create_reranker,
    get_intelligence_capabilities,
)


class AIGateway:
    """
    Façade AI Gateway (Phase 3 spec).
    Tous les agents passent par ce routeur — jamais de nom de modèle hardcodé.
    """

    def __init__(
        self,
        settings: AISettings | None = None,
        llm: LLMProvider | None = None,
        embeddings: EmbeddingProvider | None = None,
        reranker: RerankerProvider | None = None,
    ) -> None:
        self.settings = settings or get_ai_settings()
        self.llm = llm or create_llm_provider(self.settings)
        self.embeddings = embeddings or create_embedding_provider(self.settings)
        self.reranker = reranker or create_reranker(self.settings)
        self.intent_classifier = IntentClassifierLLM(llm=self.llm)
        self.reasoning = ReasoningLLMAgent(llm=self.llm)
        self.planning = PlanningLLMAgent(llm=self.llm)
        self.vision = VisionAgent(llm=self.llm)
        self.translation = TranslationLLMAgent(llm=self.llm)

    @property
    def capabilities(self) -> IntelligenceCapabilities:
        return get_intelligence_capabilities(self.settings)


def create_ai_gateway(settings: AISettings | None = None) -> AIGateway:
    return AIGateway(settings=settings)
