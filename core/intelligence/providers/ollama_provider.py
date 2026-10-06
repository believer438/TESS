"""Provider Ollama natif, sans coût réseau ni raisonnement caché inutile."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from core.intelligence.base import LLMProvider
from core.intelligence.config import AISettings
from core.intelligence.prompt_budget import bound_messages, estimate_prompt_tokens
from core.intelligence.types import LLMMessage, LLMResponse, LLMStreamChunk, LLMUsage

logger = logging.getLogger(__name__)


class OllamaLLMProvider(LLMProvider):
    """Appelle l'API native Ollama pour contrôler explicitement ``think``."""

    def __init__(self, settings: AISettings) -> None:
        self._settings = settings
        self._base_url = settings.ollama_base_url.rstrip("/")
        self._model = settings.ollama_model

    @property
    def provider_name(self) -> str:
        return "ollama"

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
        except ImportError as exc:
            raise RuntimeError("httpx requis pour le provider Ollama") from exc

        messages = bound_messages(messages, max_chars=self._settings.ai_prompt_char_budget)
        logger.info(
            "llm_prompt provider=ollama chars=%d estimated_tokens=%d messages=%d",
            sum(len(item.content) for item in messages),
            estimate_prompt_tokens(messages),
            len(messages),
        )
        options: dict[str, Any] = {
            "temperature": (
                temperature if temperature is not None else self._settings.ai_temperature
            ),
            "num_predict": max_tokens or self._settings.ai_max_tokens,
            "num_ctx": max(1024, min(self._settings.ollama_context_tokens, 4096)),
        }
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": item.role.value, "content": item.content} for item in messages],
            "stream": False,
            # qwen3 peut consommer toute la sortie en raisonnement interne
            # pour une salutation. TESS demande une réponse utile directement.
            "think": False,
            # Évite de recharger Qwen sur chaque tour après une période courte
            # d'inactivité; le temps de chargement à froid ne doit pas devenir
            # une indisponibilité artificielle du dialogue.
            "keep_alive": "10m",
            "options": options,
        }
        # qwen3:0.6b devient beaucoup plus lent avec le mode ``format=json``
        # sur cette petite CPU. Le prompt demande déjà le schéma; TESS parse
        # et valide la sortie avant de l'utiliser.

        async with httpx.AsyncClient(timeout=self._settings.ollama_timeout_seconds) as client:
            response = await client.post(f"{self._base_url}/api/chat", json=payload)
            response.raise_for_status()
            data = response.json()

        content = str((data.get("message") or {}).get("content") or "")
        structured = None
        if json_mode:
            try:
                structured = json.loads(content)
            except json.JSONDecodeError:
                structured = None
        usage = LLMUsage(
            prompt_tokens=int(data.get("prompt_eval_count") or 0),
            completion_tokens=int(data.get("eval_count") or 0),
            total_tokens=(
                int(data.get("prompt_eval_count") or 0)
                + int(data.get("eval_count") or 0)
            ),
        )
        return LLMResponse(
            content=content,
            model=data.get("model", self._model),
            provider=self.provider_name,
            usage=usage,
            structured=structured,
            fallback=False,
        )

    async def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Stream Ollama message deltas as they are generated."""
        try:
            import httpx
        except ImportError as exc:
            raise RuntimeError("httpx requis pour le provider Ollama") from exc
        messages = bound_messages(messages, max_chars=self._settings.ai_prompt_char_budget)
        options: dict[str, Any] = {
            "temperature": temperature if temperature is not None else self._settings.ai_temperature,
            "num_predict": max_tokens or self._settings.ai_max_tokens,
            "num_ctx": max(1024, min(self._settings.ollama_context_tokens, 4096)),
        }
        payload = {
            "model": self._model,
            "messages": [{"role": item.role.value, "content": item.content} for item in messages],
            "stream": True,
            "think": False,
            "keep_alive": "10m",
            "options": options,
        }
        async with httpx.AsyncClient(timeout=self._settings.ollama_timeout_seconds) as client:
            async with client.stream("POST", f"{self._base_url}/api/chat", json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    message = data.get("message") or {}
                    content = str(message.get("content") or "")
                    done = bool(data.get("done"))
                    usage = None
                    if done:
                        usage = LLMUsage(
                            prompt_tokens=int(data.get("prompt_eval_count") or 0),
                            completion_tokens=int(data.get("eval_count") or 0),
                            total_tokens=(
                                int(data.get("prompt_eval_count") or 0)
                                + int(data.get("eval_count") or 0)
                            ),
                        )
                    if content or done:
                        yield LLMStreamChunk(
                            content=content,
                            provider=self.provider_name,
                            model=data.get("model", self._model),
                            done=done,
                            usage=usage,
                        )


__all__ = ["OllamaLLMProvider"]
