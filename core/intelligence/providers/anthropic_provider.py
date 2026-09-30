"""Provider Anthropic — complétion Claude."""

from __future__ import annotations

import json
import logging
from typing import Any

from core.intelligence.base import EmbeddingProvider, LLMProvider
from core.intelligence.config import AISettings
from core.intelligence.providers.heuristic import HeuristicEmbeddingProvider, HeuristicLLMProvider
from core.intelligence.types import EmbeddingResult, LLMMessage, LLMResponse, LLMRole, LLMUsage

logger = logging.getLogger(__name__)


class AnthropicLLMProvider(LLMProvider):
    def __init__(self, settings: AISettings) -> None:
        self._settings = settings
        self._fallback = HeuristicLLMProvider()

    @property
    def provider_name(self) -> str:
        return "anthropic"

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
            return await self._fallback.complete(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
            )

        system_parts = [m.content for m in messages if m.role == LLMRole.SYSTEM]
        user_messages = [
            {"role": "user" if m.role == LLMRole.USER else "assistant", "content": m.content}
            for m in messages
            if m.role != LLMRole.SYSTEM
        ]

        payload: dict[str, Any] = {
            "model": self._settings.ai_anthropic_model,
            "max_tokens": max_tokens or self._settings.ai_max_tokens,
            "temperature": temperature if temperature is not None else self._settings.ai_temperature,
            "messages": user_messages or [{"role": "user", "content": ""}],
        }
        if system_parts:
            payload["system"] = "\n".join(system_parts)
        if json_mode:
            payload["system"] = (payload.get("system", "") + "\nRéponds uniquement en JSON valide.").strip()

        headers = {
            "x-api-key": self._settings.ai_api_key or "",
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self._settings.ai_timeout_seconds) as client:
                response = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            logger.warning("Anthropic LLM indisponible (%s) — fallback heuristique", exc)
            return await self._fallback.complete(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
            )

        blocks = data.get("content", [])
        content = "".join(block.get("text", "") for block in blocks if block.get("type") == "text")
        usage_raw = data.get("usage", {})
        structured = None
        if json_mode:
            try:
                structured = json.loads(content)
            except json.JSONDecodeError:
                structured = None

        return LLMResponse(
            content=content,
            model=data.get("model", self._settings.ai_anthropic_model),
            provider=self.provider_name,
            usage=LLMUsage(
                prompt_tokens=usage_raw.get("input_tokens", 0),
                completion_tokens=usage_raw.get("output_tokens", 0),
                total_tokens=usage_raw.get("input_tokens", 0) + usage_raw.get("output_tokens", 0),
            ),
            structured=structured,
            fallback=False,
        )


class AnthropicEmbeddingProvider(EmbeddingProvider):
    """Anthropic n'expose pas d'API embeddings — fallback heuristique."""

    def __init__(self, settings: AISettings) -> None:
        self._fallback = HeuristicEmbeddingProvider(settings.vector_dimension)

    @property
    def provider_name(self) -> str:
        return "anthropic-heuristic-embed"

    async def embed(self, text: str) -> EmbeddingResult:
        result = await self._fallback.embed(text)
        return result.model_copy(update={"provider": self.provider_name, "fallback": True})
