"""Provider OpenAI — complétion et embeddings."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import AsyncIterator
from typing import Any

from core.intelligence.base import EmbeddingProvider, LLMProvider
from core.intelligence.config import AISettings
from core.intelligence.providers.heuristic import HeuristicEmbeddingProvider, HeuristicLLMProvider
from core.intelligence.prompt_budget import bound_messages, estimate_prompt_tokens
from core.intelligence.types import EmbeddingResult, LLMMessage, LLMResponse, LLMStreamChunk, LLMUsage

logger = logging.getLogger(__name__)

# Les composants TESS créent plusieurs façades LLM (intent, dialogue,
# planning). Le cooldown doit donc être partagé entre leurs instances, sinon
# chaque façade répète immédiatement le même appel Groq après un 429.
_RATE_LIMIT_COOLDOWNS: dict[str, float] = {}
_RATE_LIMIT_NOTICE_AT: dict[str, float] = {}


def _failure_cooldown_seconds(
    status_code: int | None,
    retry_after: str | None = None,
) -> float:
    """Bound repeated waits when a provider is known to be unavailable."""
    if status_code == 429:
        if retry_after:
            try:
                # Providers usually return a short number of seconds. Keep a
                # small safety margin without turning a three-second quota
                # response into a minute-long outage.
                return min(15.0, max(2.0, float(retry_after) + 0.5))
            except (TypeError, ValueError):
                pass
        return 60.0
    if status_code in {401, 402, 403}:
        # Credentials, billing and permission failures will not recover on a
        # second request made milliseconds later.
        return 30.0
    if status_code is not None and status_code >= 500:
        return 5.0
    return 5.0


def _retry_after_from_message(message: str | None) -> float | None:
    """Extrait le délai annoncé par un provider lorsqu'il n'envoie pas d'en-tête.

    Groq communique parfois son quota OTPM uniquement dans le texte JSON de
    l'erreur (par exemple « try again in 1.56s »). Sans cette lecture, chaque
    façade cognitive retente avant le délai réel et transforme un quota
    temporaire en cascade de réponses indisponibles.
    """
    if not message:
        return None
    match = re.search(r"(?:try again in|retry after)\s*([0-9]+(?:\.[0-9]+)?)\s*s", message, re.IGNORECASE)
    if not match:
        return None
    try:
        return float(match.group(1))
    except (TypeError, ValueError):
        return None


class OpenAILLMProvider(LLMProvider):
    def __init__(
        self,
        settings: AISettings,
        *,
        provider_name: str = "openai",
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        fallback: LLMProvider | None = None,
        fallback_to_heuristic: bool = False,
    ) -> None:
        self._settings = settings
        self._provider_name = provider_name
        self._api_key = api_key if api_key is not None else settings.ai_api_key
        self._base_url = base_url if base_url is not None else settings.ai_base_url
        self._model = model if model is not None else settings.ai_model
        self._fallback = fallback if fallback is not None else (
            HeuristicLLMProvider() if fallback_to_heuristic else None
        )
        self._fallback_to_heuristic = fallback_to_heuristic
        self._cooldown_key = f"{provider_name}:{self._base_url}:{self._model}"

    @property
    def provider_name(self) -> str:
        return self._provider_name

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        now = time.monotonic()
        if now < _RATE_LIMIT_COOLDOWNS.get(self._cooldown_key, 0.0):
            return await self._on_unavailable(
                messages, temperature=temperature, max_tokens=max_tokens, json_mode=json_mode,
            )
        try:
            import httpx
        except ImportError:
            return await self._on_unavailable(
                messages, temperature=temperature, max_tokens=max_tokens, json_mode=json_mode,
            )

        messages = bound_messages(messages, max_chars=self._settings.ai_prompt_char_budget)
        logger.info(
            "llm_prompt provider=%s chars=%d estimated_tokens=%d messages=%d",
            self._provider_name,
            sum(len(item.content) for item in messages),
            estimate_prompt_tokens(messages),
            len(messages),
        )
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": m.role.value, "content": m.content} for m in messages],
            "temperature": temperature if temperature is not None else self._settings.ai_temperature,
            "max_tokens": max_tokens or self._settings.ai_max_tokens,
        }
        # Groq peut rejeter côté serveur certains petits modèles lorsqu'on
        # active response_format=json_object, même si le prompt demande déjà
        # un JSON. On laisse alors TESS parser et valider la sortie, comme
        # pour les autres réponses structurées invalides.
        if json_mode and self._provider_name != "groq":
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self._settings.ai_timeout_seconds) as client:
                response = await client.post(
                    f"{self._base_url.rstrip('/')}/chat/completions",
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            status_code = getattr(locals().get("response", None), "status_code", None)
            reason = f"HTTP {status_code}" if status_code else type(exc).__name__
            response = locals().get("response")
            if response is not None:
                try:
                    error_payload = response.json()
                    provider_message = error_payload.get("error", {}).get("message")
                    if isinstance(provider_message, str) and provider_message.strip():
                        reason = f"{reason}: {provider_message.strip()[:240]}"
                except Exception:
                    # The provider may return a non-JSON gateway error. Keep
                    # the safe status-only diagnostic in that case.
                    pass
            # A provider failure is shared by every cognitive facade. Without
            # this breaker, intent, planning and dialogue each wait for the
            # same dead provider before the gateway can answer.
            retry_after = None
            if response is not None:
                retry_after = response.headers.get("retry-after")
            if retry_after is None:
                parsed_retry_after = _retry_after_from_message(reason)
                if parsed_retry_after is not None:
                    retry_after = str(parsed_retry_after)
            cooldown = _failure_cooldown_seconds(status_code, retry_after)
            _RATE_LIMIT_COOLDOWNS[self._cooldown_key] = time.monotonic() + cooldown
            notice_at = _RATE_LIMIT_NOTICE_AT.get(self._cooldown_key, 0.0)
            if time.monotonic() >= notice_at:
                logger.warning(
                    "%s indisponible (%s) — cooldown de %.0fs",
                    self._provider_name,
                    reason,
                    cooldown,
                )
                _RATE_LIMIT_NOTICE_AT[self._cooldown_key] = time.monotonic() + cooldown
            return await self._on_unavailable(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
                reason=reason,
            )

        choice = data["choices"][0]["message"]["content"]
        usage_raw = data.get("usage", {})
        raw_cost = usage_raw.get("cost")
        try:
            cost_usd = float(raw_cost) if raw_cost is not None else None
        except (TypeError, ValueError):
            cost_usd = None
        structured = None
        if json_mode:
            try:
                structured = json.loads(choice)
            except json.JSONDecodeError:
                structured = None

        return LLMResponse(
            content=choice,
            model=data.get("model", self._model),
            provider=self.provider_name,
            usage=LLMUsage(
                prompt_tokens=usage_raw.get("prompt_tokens", 0),
                completion_tokens=usage_raw.get("completion_tokens", 0),
                total_tokens=usage_raw.get("total_tokens", 0),
                cost_usd=cost_usd,
            ),
            structured=structured,
            fallback=False,
        )

    async def _on_unavailable(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None,
        max_tokens: int | None,
        json_mode: bool,
        reason: str | None = None,
    ) -> LLMResponse:
        if self._fallback is not None:
            return await self._fallback.complete(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
            )
        suffix = f" ({reason})" if reason else ""
        raise RuntimeError(f"LLM provider {self._provider_name} indisponible{suffix}")

    async def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Stream OpenAI-compatible SSE deltas without exposing reasoning."""
        import httpx

        messages = bound_messages(messages, max_chars=self._settings.ai_prompt_char_budget)
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": item.role.value, "content": item.content} for item in messages],
            "temperature": temperature if temperature is not None else self._settings.ai_temperature,
            "max_tokens": max_tokens or self._settings.ai_max_tokens,
            "stream": True,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        async with httpx.AsyncClient(timeout=self._settings.ai_timeout_seconds) as client:
            async with client.stream(
                "POST", f"{self._base_url.rstrip('/')}/chat/completions",
                headers=headers, json=payload,
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        yield LLMStreamChunk(content="", provider=self.provider_name, model=self._model, done=True)
                        break
                    data = json.loads(raw)
                    choice = (data.get("choices") or [{}])[0]
                    delta = choice.get("delta") or {}
                    content = str(delta.get("content") or "")
                    if content:
                        yield LLMStreamChunk(content=content, provider=self.provider_name, model=data.get("model", self._model))


class OpenAIEmbeddingProvider(EmbeddingProvider):
    def __init__(
        self,
        settings: AISettings,
        *,
        provider_name: str = "openai",
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ) -> None:
        self._settings = settings
        self._provider_name = provider_name
        self._api_key = api_key if api_key is not None else settings.ai_api_key
        self._base_url = base_url if base_url is not None else settings.ai_base_url
        self._model = model if model is not None else settings.ai_embedding_model
        self._fallback = HeuristicEmbeddingProvider(settings.vector_dimension)

    @property
    def provider_name(self) -> str:
        return self._provider_name

    async def embed(self, text: str) -> EmbeddingResult:
        cooldown_key = f"embedding:{self._provider_name}:{self._base_url}:{self._model}"
        if time.monotonic() < _RATE_LIMIT_COOLDOWNS.get(cooldown_key, 0.0):
            return await self._fallback.embed(text)
        try:
            import httpx
        except ImportError:
            return await self._fallback.embed(text)

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "input": text,
            "dimensions": self._settings.vector_dimension,
        }

        try:
            async with httpx.AsyncClient(timeout=self._settings.ai_timeout_seconds) as client:
                response = await client.post(
                    f"{self._base_url.rstrip('/')}/embeddings",
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            status_code = getattr(locals().get("response", None), "status_code", None)
            response = locals().get("response")
            retry_after = response.headers.get("retry-after") if response is not None else None
            _RATE_LIMIT_COOLDOWNS[cooldown_key] = time.monotonic() + _failure_cooldown_seconds(
                status_code, retry_after
            )
            logger.warning("OpenAI embeddings indisponibles (%s) — fallback heuristique", exc)
            return await self._fallback.embed(text)

        vector = data["data"][0]["embedding"]
        return EmbeddingResult(
            vector=vector,
            model=data.get("model", self._model),
            provider=self.provider_name,
            fallback=False,
        )
