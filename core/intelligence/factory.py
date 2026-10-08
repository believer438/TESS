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
    HeuristicReranker,
    StubSTTProvider,
    StubTTSProvider,
)
from core.intelligence.providers.openai_provider import OpenAIEmbeddingProvider, OpenAILLMProvider
from core.intelligence.providers.ollama_provider import OllamaLLMProvider
from core.intelligence.providers.llm_gateway import LLMGateway


def create_llm_provider(
    settings: AISettings | None = None,
    *,
    provider_override: AIProviderName | None = None,
) -> LLMProvider:
    cfg = settings or get_ai_settings()
    provider = provider_override or cfg.effective_provider()
    if provider == AIProviderName.OPENROUTER:
        primary = OpenAILLMProvider(
            cfg,
            provider_name="openrouter",
            api_key=cfg.openrouter_api_key or cfg.ai_api_key,
            base_url=cfg.openrouter_base_url,
            model=cfg.openrouter_model,
            fallback_to_heuristic=False,
        )
        groq_key = cfg.groq_api_key or cfg.ai_api_key
        fallback = (
            OpenAILLMProvider(
                cfg,
                provider_name="groq",
                api_key=groq_key,
                base_url=cfg.groq_base_url,
                model=cfg.groq_model,
                fallback_to_heuristic=False,
            )
            if groq_key
            else None
        )
        # Le fallback Groq utilise un modèle conversationnel disponible et
        # adapté à une enveloppe courte; il ne consomme pas toute sa sortie
        # en raisonnement interne comme certains modèles reasoning.
        # Groq applique une limite de sortie par minute. Les réponses TESS
        # sont courtes ; réserver 96 tokens suffit au contrat structuré tout
        # en évitant de consommer 128 tokens pour chaque repli.
        return LLMGateway(primary, fallback, fallback_max_tokens=160)
    if provider in {AIProviderName.OPENAI, AIProviderName.GROQ}:
        if provider == AIProviderName.GROQ:
            primary = OpenAILLMProvider(
                cfg,
                provider_name=provider.value,
                api_key=cfg.groq_api_key or cfg.ai_api_key,
                base_url=cfg.groq_base_url if cfg.groq_api_key else cfg.ai_base_url,
                model=cfg.groq_model if cfg.groq_api_key else cfg.ai_model,
                fallback_to_heuristic=False,
            )
            # La production peut utiliser Groq comme voie principale lorsque
            # le modèle gratuit OpenRouter est en 429. OpenRouter reste un
            # repli API ; l'heuristique ne remplace jamais le cerveau LLM.
            openrouter_key = cfg.openrouter_api_key or cfg.ai_api_key
            fallback = (
                OpenAILLMProvider(
                    cfg,
                    provider_name="openrouter",
                    api_key=openrouter_key,
                    base_url=cfg.openrouter_base_url,
                    model=cfg.openrouter_model,
                    fallback_to_heuristic=False,
                )
                if openrouter_key
                else None
            )
            return LLMGateway(primary, fallback, fallback_max_tokens=160)
        return LLMGateway(
            OpenAILLMProvider(cfg, provider_name=provider.value, fallback_to_heuristic=False),
            HeuristicLLMProvider(),
        )
    if provider == AIProviderName.AZURE_OPENAI:
        return LLMGateway(AzureOpenAILLMProvider(cfg), HeuristicLLMProvider())
    if provider == AIProviderName.ANTHROPIC:
        return LLMGateway(AnthropicLLMProvider(cfg), HeuristicLLMProvider())
    if provider == AIProviderName.OLLAMA:
        # Aucun fallback cloud : le mode local ne consomme jamais de tokens
        # distants lorsque le runtime local est indisponible.
        return LLMGateway(OllamaLLMProvider(cfg))
    return HeuristicLLMProvider()


def create_embedding_provider(settings: AISettings | None = None) -> EmbeddingProvider:
    cfg = settings or get_ai_settings()
    provider = cfg.effective_provider()
    if provider == AIProviderName.OPENROUTER:
        return OpenAIEmbeddingProvider(
            cfg,
            provider_name="openrouter",
            api_key=cfg.openrouter_api_key or cfg.ai_api_key,
            base_url=cfg.openrouter_base_url,
            model=cfg.openrouter_embedding_model,
        )
    if provider == AIProviderName.OPENAI:
        return OpenAIEmbeddingProvider(cfg)
    if provider == AIProviderName.AZURE_OPENAI:
        return AzureOpenAIEmbeddingProvider(cfg)
    if provider == AIProviderName.ANTHROPIC:
        return AnthropicEmbeddingProvider(cfg)
    if provider == AIProviderName.OLLAMA:
        # Le modèle conversationnel local n'est pas supposé fournir des
        # embeddings; ne lançons pas un appel réseau supplémentaire.
        return HeuristicEmbeddingProvider(cfg.vector_dimension)
    return HeuristicEmbeddingProvider(cfg.vector_dimension)


def create_reranker(settings: AISettings | None = None):
    """Create the cheapest safe reranker; model-backed variants are pluggable."""
    return HeuristicReranker()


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
        embedding_available=not embed.provider_name == "heuristic" and not fallback,
        stt_available=False,
        tts_available=False,
        llm_provider=llm.provider_name,
        embedding_provider=embed.provider_name,
        stt_provider=stt.provider_name,
        tts_provider=tts.provider_name,
        fallback_mode=fallback,
    )
