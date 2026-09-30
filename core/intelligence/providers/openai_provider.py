"""Provider OpenAI — complétion et embeddings."""

from __future__ import annotations

import json
import logging
from typing import Any

from core.intelligence.base import EmbeddingProvider, LLMProvider
from core.intelligence.config import AISettings
from core.intelligence.providers.heuristic import HeuristicEmbeddingProvider, HeuristicLLMProvider
from core.intelligence.types import EmbeddingResult, LLMMessage, LLMResponse, LLMUsage

logger = logging.getLogger(__name__)


class OpenAILLMProvider(LLMProvider):
    def __init__(self, settings: AISettings) -> None:
        self._settings = settings
        self._fallback = HeuristicLLMProvider()

    @property
    def provider_name(self) -> str:
        return "openai"

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        try:
            import httpx
        except ImportError:
            logger.warning("httpx absent — fallback heuristique OpenAI LLM")
            return await self._fallback.complete(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
            )

        payload: dict[str, Any] = {
            "model": self._settings.ai_model,
            "messages": [{"role": m.role.value, "content": m.content} for m in messages],
            "temperature": temperature if temperature is not None else self._settings.ai_temperature,
            "max_tokens": max_tokens or self._settings.ai_max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self._settings.ai_api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self._settings.ai_timeout_seconds) as client:
                response = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            logger.warning("OpenAI LLM indisponible (%s) — fallback heuristique", exc)
            return await self._fallback.complete(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
            )

        choice = data["choices"][0]["message"]["content"]
        usage_raw = data.get("usage", {})
        structured = None
        if json_mode:
            try:
                structured = json.loads(choice)
            except json.JSONDecodeError:
                structured = None

        return LLMResponse(
            content=choice,
            model=data.get("model", self._settings.ai_model),
            provider=self.provider_name,
            usage=LLMUsage(
                prompt_tokens=usage_raw.get("prompt_tokens", 0),
                completion_tokens=usage_raw.get("completion_tokens", 0),
                total_tokens=usage_raw.get("total_tokens", 0),
            ),
            structured=structured,
            fallback=False,
        )


class OpenAIEmbeddingProvider(EmbeddingProvider):
    def __init__(self, settings: AISettings) -> None:
        self._settings = settings
        self._fallback = HeuristicEmbeddingProvider(settings.vector_dimension)

    @property
    def provider_name(self) -> str:
        return "openai"

    async def embed(self, text: str) -> EmbeddingResult:
        try:
            import httpx
        except ImportError:
            return await self._fallback.embed(text)

        headers = {
            "Authorization": f"Bearer {self._settings.ai_api_key}",
            "Content-Type": "application/json",
        }
        payload = {"model": self._settings.ai_embedding_model, "input": text}

        try:
            async with httpx.AsyncClient(timeout=self._settings.ai_timeout_seconds) as client:
                response = await client.post(
                    "https://api.openai.com/v1/embeddings",
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            logger.warning("OpenAI embeddings indisponibles (%s) — fallback heuristique", exc)
            return await self._fallback.embed(text)

        vector = data["data"][0]["embedding"]
        return EmbeddingResult(
            vector=vector,
            model=data.get("model", self._settings.ai_embedding_model),
            provider=self.provider_name,
            fallback=False,
        )
