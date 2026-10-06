"""Provider heuristique — fallback sans clé API."""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

from core.intelligence.base import EmbeddingProvider, LLMProvider, RerankerProvider, STTProvider, TTSProvider
from core.intelligence.types import (
    EmbeddingResult,
    LLMMessage,
    LLMResponse,
    LLMRole,
    RerankCandidate,
    RerankResult,
    SpeechSynthesisResult,
    TranscriptionResult,
)


class HeuristicLLMProvider(LLMProvider):
    """Réponses rule-based lorsque aucun provider cloud n'est configuré."""

    @property
    def provider_name(self) -> str:
        return "heuristic"

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        user_text = _last_user_message(messages)
        structured = _heuristic_structured(user_text) if json_mode else None
        content = json.dumps(structured, ensure_ascii=False) if json_mode else _heuristic_text(user_text)
        return LLMResponse(
            content=content,
            model="heuristic-v0",
            provider=self.provider_name,
            structured=structured,
            fallback=True,
        )


class HeuristicEmbeddingProvider(EmbeddingProvider):
    """Embedding déterministe local (hash → vecteur normalisé)."""

    def __init__(self, dimension: int = 1536) -> None:
        self._dimension = dimension

    @property
    def provider_name(self) -> str:
        return "heuristic"

    async def embed(self, text: str) -> EmbeddingResult:
        vector = _hash_to_vector(text, self._dimension)
        return EmbeddingResult(
            vector=vector,
            model="heuristic-hash-v0",
            provider=self.provider_name,
            fallback=True,
        )


class HeuristicReranker(RerankerProvider):
    """Reranking local sans modèle : lexical + score vectoriel initial."""

    @property
    def provider_name(self) -> str:
        return "heuristic-reranker"

    async def rerank(
        self,
        query: str,
        candidates: list[RerankCandidate],
        *,
        top_k: int = 5,
    ) -> list[RerankResult]:
        query_terms = {
            term for term in re.findall(r"[\wÀ-ÿ]+", query.casefold())
            if len(term) >= 3
        }
        ranked: list[RerankResult] = []
        for candidate in candidates:
            content_terms = set(re.findall(r"[\wÀ-ÿ]+", candidate.content.casefold()))
            lexical = len(query_terms & content_terms) / max(1, len(query_terms))
            score = min(1.0, (0.7 * lexical) + (0.3 * max(0.0, candidate.score)))
            ranked.append(RerankResult(
                candidate_id=candidate.candidate_id,
                score=score,
                original_score=candidate.score,
            ))
        ranked.sort(key=lambda item: item.score, reverse=True)
        return ranked[:max(1, top_k)]


class StubSTTProvider(STTProvider):
    """STT stub — pipeline Voice Phase 9."""

    @property
    def provider_name(self) -> str:
        return "stub-stt"

    async def transcribe(
        self,
        audio: bytes,
        *,
        language_hint: str | None = None,
        sample_rate_hz: int = 16000,
    ) -> TranscriptionResult:
        if not audio:
            return TranscriptionResult(
                text="",
                language=language_hint or "fr-CD",
                confidence=0.0,
                provider=self.provider_name,
                fallback=True,
            )
        return TranscriptionResult(
            text="[STT stub — transcription non disponible sans Voice Service]",
            language=language_hint or "fr-CD",
            confidence=0.0,
            provider=self.provider_name,
            fallback=True,
        )


class StubTTSProvider(TTSProvider):
    """TTS stub — pipeline Voice Phase 9."""

    @property
    def provider_name(self) -> str:
        return "stub-tts"

    async def synthesize(
        self,
        text: str,
        *,
        voice: str | None = None,
        language: str = "fr-CD",
    ) -> SpeechSynthesisResult:
        duration_ms = max(500, min(len(text) * 40, 15000))
        return SpeechSynthesisResult(
            audio_format="wav",
            duration_ms=duration_ms,
            provider=self.provider_name,
            fallback=True,
            metadata={"voice": voice or "default", "language": language, "text_length": len(text)},
        )


def _last_user_message(messages: list[LLMMessage]) -> str:
    for msg in reversed(messages):
        if msg.role == LLMRole.USER:
            return msg.content
    return messages[-1].content if messages else ""


def _heuristic_text(text: str) -> str:
    lower = text.lower()
    if any(k in lower for k in ("incendie", "fire", "urgence")):
        return "Classification heuristique : urgence/incendie détectée."
    if any(k in lower for k in ("tradu", "translate", "swahili", "lingala")):
        return "Classification heuristique : demande de traduction."
    if any(k in lower for k in ("photo", "image", "où", "localisation")):
        return "Classification heuristique : analyse visuelle ou géolocalisation."
    return "Classification heuristique : intention générale."


def _heuristic_structured(text: str) -> dict[str, Any]:
    lower = text.lower()
    intent_type = "general_query"
    domain = "general"
    risk = "LOW"

    if any(k in lower for k in ("incendie", "fire", "feu")):
        intent_type, domain, risk = "report_emergency", "emergency", "CRITICAL"
    elif any(k in lower for k in ("ambulance", "médical", "medical", "hôpital")):
        intent_type, domain, risk = "medical_request", "medical", "HIGH"
    elif any(k in lower for k in ("trafic", "traffic", "circulation")):
        intent_type, domain, risk = "traffic_query", "traffic", "MEDIUM"
    elif any(k in lower for k in ("banque", "solde", "virement", "paiement")):
        intent_type, domain, risk = "banking_query", "banking", "HIGH"
    elif any(k in lower for k in ("tradu", "translate")):
        intent_type, domain = "translation_request", "communication"
    elif any(k in lower for k in ("photo", "image", "où est")):
        intent_type, domain = "visual_geolocation", "mapping"

    entities = re.findall(
        r"\b(?:incendie|fire|hôpital|hospital|banque|route|boutique|goma)\b",
        lower,
        re.IGNORECASE,
    )

    return {
        "intent_type": intent_type,
        "domain": domain,
        "risk_level": risk,
        "entities": list(dict.fromkeys(entities)),
        "confidence": 0.55,
        "reasoning": "Analyse heuristique locale — aucune clé API configurée.",
    }


def _hash_to_vector(text: str, dimension: int) -> list[float]:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    values: list[float] = []
    while len(values) < dimension:
        for i in range(0, len(digest), 4):
            chunk = digest[i : i + 4]
            if len(chunk) < 4:
                chunk = chunk.ljust(4, b"\0")
            values.append(int.from_bytes(chunk, "big") / 2**32)
            if len(values) >= dimension:
                break
        digest = hashlib.sha256(digest).digest()

    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return [v / norm for v in values]
