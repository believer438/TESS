"""Factory — instancie les providers selon TESS_AI_PROVIDER."""

from __future__ import annotations

from core.intelligence.base import (
    EmbeddingProvider,
    IntelligenceCapabilities,
    LLMProvider,
    STTProvider,
    TTSProvider,
)
from core.intelligence.config import AIProviderName, AISettings, get_ai_settings
from core.intelligence.providers.anthropic_provider import (
    AnthropicEmbeddingProvider,
    AnthropicLLMProvider,
)
from core.intelligence.providers.azure_openai_provider import (
    AzureOpenAIEmbeddingProvider,
    AzureOpenAILLMProvider,
)
from core.intelligence.providers.heuristic import (
    HeuristicEmbeddingProvider,
    HeuristicLLMProvider,
    StubSTTProvider,
    StubTTSProvider,
)
from core.intelligence.providers.openai_provider import OpenAIEmbeddingProvider, OpenAILLMProvider


def create_llm_provider(settings: AISettings | None = None) -> LLMProvider:
    cfg = settings or get_ai_settings()
    provider = cfg.effective_provider()
    if provider == AIProviderName.OPENAI:
        return OpenAILLMProvider(cfg)
    if provider == AIProviderName.AZURE_OPENAI:
        return AzureOpenAILLMProvider(cfg)
    if provider == AIProviderName.ANTHROPIC:
        return AnthropicLLMProvider(cfg)
    return HeuristicLLMProvider()


def create_embedding_provider(settings: AISettings | None = None) -> EmbeddingProvider:
    cfg = settings or get_ai_settings()
    provider = cfg.effective_provider()
    if provider == AIProviderName.OPENAI:
        return OpenAIEmbeddingProvider(cfg)
    if provider == AIProviderName.AZURE_OPENAI:
        return AzureOpenAIEmbeddingProvider(cfg)
    if provider == AIProviderName.ANTHROPIC:
        return AnthropicEmbeddingProvider(cfg)
    return HeuristicEmbeddingProvider(cfg.vector_dimension)


def create_stt_provider() -> STTProvider:
    return StubSTTProvider()


def create_tts_provider() -> TTSProvider:
    return StubTTSProvider()


def get_intelligence_capabilities(settings: AISettings | None = None) -> IntelligenceCapabilities:
    cfg = settings or get_ai_settings()
    effective = cfg.effective_provider()
    fallback = effective == AIProviderName.HEURISTIC
    llm = create_llm_provider(cfg)
    embed = create_embedding_provider(cfg)
    stt = create_stt_provider()
    tts = create_tts_provider()
    return IntelligenceCapabilities(
        llm_available=not fallback,
        embedding_available=not fallback and effective != AIProviderName.ANTHROPIC,
        stt_available=False,
        tts_available=False,
        llm_provider=llm.provider_name,
        embedding_provider=embed.provider_name,
        stt_provider=stt.provider_name,
        tts_provider=tts.provider_name,
        fallback_mode=fallback,
    )
