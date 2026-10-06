"""
Couche Intelligence IA TESS — AI Gateway multi-provider.

Configuration via variables d'environnement (TESS_AI_*).
Fallback heuristique automatique si aucune clé API.
"""

from core.intelligence.agents import (
    IntentClassifierLLM,
    PlanningLLMAgent,
    ReasoningLLMAgent,
    TranslationLLMAgent,
    VisionAgent,
)
from core.intelligence.base import (
    EmbeddingProvider,
    IntelligenceCapabilities,
    LLMProvider,
    RerankerProvider,
    STTProvider,
    TTSProvider,
)
from core.intelligence.config import AIProviderName, AISettings, VectorBackend, get_ai_settings
from core.intelligence.factory import (
    create_embedding_provider,
    create_llm_provider,
    create_reranker,
    create_stt_provider,
    create_tts_provider,
    get_intelligence_capabilities,
)
from core.intelligence.gateway import AIGateway, create_ai_gateway
from core.intelligence.types import (
    EmbeddingResult,
    RerankCandidate,
    RerankResult,
    LLMCallMetrics,
    LLMMessage,
    LLMResponse,
    LLMRole,
    PlanningResult,
    ReasoningResult,
    TranslationResult,
    VisionAnalysisResult,
)

__all__ = [
    "AIGateway",
    "AIProviderName",
    "AISettings",
    "EmbeddingProvider",
    "EmbeddingResult",
    "RerankerProvider",
    "RerankCandidate",
    "RerankResult",
    "IntentClassifierLLM",
    "IntelligenceCapabilities",
    "LLMMessage",
    "LLMCallMetrics",
    "LLMProvider",
    "LLMResponse",
    "LLMRole",
    "PlanningLLMAgent",
    "PlanningResult",
    "ReasoningLLMAgent",
    "ReasoningResult",
    "STTProvider",
    "TTSProvider",
    "TranslationLLMAgent",
    "TranslationResult",
    "VectorBackend",
    "VisionAgent",
    "VisionAnalysisResult",
    "create_ai_gateway",
    "create_embedding_provider",
    "create_llm_provider",
    "create_reranker",
    "create_stt_provider",
    "create_tts_provider",
    "get_ai_settings",
    "get_intelligence_capabilities",
]
