"""Interfaces async multi-provider pour LLM, embeddings et voix."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from pydantic import BaseModel

from core.intelligence.types import (
    EmbeddingResult,
    LLMMessage,
    LLMResponse,
    LLMStreamChunk,
    RerankCandidate,
    RerankResult,
    SpeechSynthesisResult,
    TranscriptionResult,
)


class LLMProvider(ABC):
    """Contrat async pour complétion de texte / JSON structuré."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        raise NotImplementedError

    async def complete_json(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        return await self.complete(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            json_mode=True,
        )

    async def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Compatibility stream; concrete providers can emit true chunks."""
        response = await self.complete(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            json_mode=json_mode,
        )
        yield LLMStreamChunk(
            content=response.content,
            provider=response.provider,
            model=response.model,
            done=True,
            usage=response.usage,
        )


class EmbeddingProvider(ABC):
    """Contrat async pour embeddings sémantiques."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    async def embed(self, text: str) -> EmbeddingResult:
        raise NotImplementedError

    async def embed_batch(self, texts: list[str]) -> list[EmbeddingResult]:
        return [await self.embed(text) for text in texts]


class RerankerProvider(ABC):
    """Contrat de reranking après la recherche vectorielle."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    async def rerank(
        self,
        query: str,
        candidates: list[RerankCandidate],
        *,
        top_k: int = 5,
    ) -> list[RerankResult]:
        raise NotImplementedError


class STTProvider(ABC):
    """Speech-to-Text — stub Phase 0, prêt pour Voice Service."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    async def transcribe(
        self,
        audio: bytes,
        *,
        language_hint: str | None = None,
        sample_rate_hz: int = 16000,
    ) -> TranscriptionResult:
        raise NotImplementedError


class TTSProvider(ABC):
    """Text-to-Speech — stub Phase 0, prêt pour TESS Sheet."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    async def synthesize(
        self,
        text: str,
        *,
        voice: str | None = None,
        language: str = "fr-CD",
    ) -> SpeechSynthesisResult:
        raise NotImplementedError


class IntelligenceCapabilities(BaseModel):
    """État runtime des capacités IA disponibles."""

    llm_available: bool
    embedding_available: bool
    stt_available: bool
    tts_available: bool
    llm_provider: str
    embedding_provider: str
    stt_provider: str
    tts_provider: str
    fallback_mode: bool
