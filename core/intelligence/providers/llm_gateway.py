"""Failover LLM Gateway — provider-neutral cognitive entry point."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime

from core.intelligence.base import LLMProvider
from core.intelligence.prompt_budget import PromptBudgetExceeded, fit_messages_to_token_budget
from core.intelligence.request_budget import current_budget
from core.intelligence.types import LLMCallMetrics, LLMMessage, LLMResponse, LLMStreamChunk

logger = logging.getLogger(__name__)


class LLMGateway(LLMProvider):
    """Route chaque génération vers le primaire puis le fallback configuré.

    Les couches de cognition ne connaissent que ce contrat. Un provider ne
    peut donc pas être appelé directement par l'orchestrateur ou un agent.
    """

    def __init__(
        self,
        primary: LLMProvider,
        fallback: LLMProvider | None = None,
        *,
        fallback_max_tokens: int | None = None,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._fallback_max_tokens = fallback_max_tokens
        self.last_response: LLMResponse | None = None
        self.last_error: str | None = None
        self.last_provider: str | None = None
        self.last_success_at: datetime | None = None
        self.last_metrics: LLMCallMetrics | None = None
        self.last_fallback_used: bool = False
        # Évite qu'une panne simultanée primaire/fallback déclenche plusieurs
        # appels immédiats depuis les façades intent/dialogue/planning.
        self._unavailable_until = 0.0

    @property
    def provider_name(self) -> str:
        return "llm-gateway"

    @property
    def primary_provider_name(self) -> str:
        """Expose the selected primary without breaking provider neutrality."""
        return self._primary.provider_name

    @property
    def runtime_status(self) -> str:
        """Observed health without issuing a new provider request."""
        if self.last_response is None:
            return "UNKNOWN"
        return (
            "DEGRADED"
            if self.last_response.fallback or self.last_fallback_used
            else "UP"
        )

    def health_snapshot(self) -> dict[str, object | None]:
        metrics = self.last_metrics
        retry_after = max(0.0, self._unavailable_until - time.monotonic())
        return {
            "status": self.runtime_status,
            "provider": self.last_provider or self.provider_name,
            "last_success_at": self.last_success_at.isoformat() if self.last_success_at else None,
            "last_error": self.last_error,
            "last_model": metrics.model if metrics else None,
            "last_duration_ms": metrics.duration_ms if metrics else None,
            "last_call_status": metrics.status if metrics else None,
            "fallback_used": self.last_fallback_used,
            "retry_after_seconds": round(retry_after, 3) if retry_after else None,
            "last_usage": (
                {
                    "prompt_tokens": metrics.prompt_tokens,
                    "completion_tokens": metrics.completion_tokens,
                    "total_tokens": metrics.total_tokens,
                    "cost_usd": metrics.cost_usd,
                }
                if metrics else None
            ),
        }

    def _record_metrics(
        self,
        response: LLMResponse,
        *,
        started: float,
        status: str,
        fallback: bool,
        error: str | None = None,
    ) -> None:
        usage = response.usage
        self.last_metrics = LLMCallMetrics(
            provider=response.provider,
            model=response.model,
            status=status,
            duration_ms=max(0, int((time.monotonic() - started) * 1000)),
            fallback=fallback,
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            total_tokens=usage.total_tokens,
            cost_usd=usage.cost_usd,
            error=error[:500] if error else None,
        )

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        started = time.monotonic()
        if time.monotonic() < self._unavailable_until:
            # Le provider a déjà échoué dans cette courte fenêtre. Ne pas
            # retenter ni le primaire ni le fallback : le caller reçoit une
            # indisponibilité honnête et peut appliquer son propre fallback
            # canonique vérifié.
            return self._unavailable_response(started=started)
        budget = current_budget()
        primary_messages = messages
        if budget is not None:
            try:
                primary_messages = fit_messages_to_token_budget(
                    messages,
                    max_prompt_tokens=max(1, budget.max_provider_tokens - max(0, int(max_tokens or 0))),
                )
            except PromptBudgetExceeded as exc:
                return self._budget_response(started=started, reason=str(exc))
        if budget is not None:
            budget.reserve(primary_messages, max_tokens)
        primary_failure: str | None = None
        try:
            response = await self._primary.complete(
                primary_messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
            )
            duration_ms = int((time.monotonic() - started) * 1000)
            logger.info(
                "llm_gateway provider=%s model=%s status=success duration_ms=%d fallback=false",
                response.provider,
                response.model,
                duration_ms,
            )
            self._record_metrics(response, started=started, status="success", fallback=False)
            self.last_response = response
            self.last_provider = response.provider
            self.last_error = None
            self.last_fallback_used = False
            self._unavailable_until = 0.0
            self.last_success_at = datetime.now(UTC)
            if budget is not None:
                budget.record(response, duration_ms=duration_ms)
            return response
        except Exception as primary_error:
            logger.warning(
                "llm_gateway primary=%s failed duration_ms=%d error=%s",
                self._primary.provider_name,
                int((time.monotonic() - started) * 1000),
                primary_error,
            )
            primary_failure = f"{self._primary.provider_name}: {primary_error}"[:500]
            self.last_error = primary_failure
            if budget is not None:
                budget.release_failed_provider(primary_messages)

        if self._fallback is not None:
            fallback_started = time.monotonic()
            fallback_tokens = self._fallback_max_tokens or max_tokens
            fallback_messages = messages
            if budget is not None:
                try:
                    fallback_messages = fit_messages_to_token_budget(
                        messages,
                        max_prompt_tokens=max(1, budget.max_provider_tokens - max(0, int(fallback_tokens or 0))),
                    )
                except PromptBudgetExceeded as exc:
                    return self._budget_response(started=started, reason=str(exc))
            try:
                # Le fallback est un véritable second appel provider : il
                # reste observable, mais il appartient à la même opération
                # cognitive que le primaire. Il ne doit donc pas être bloqué
                # par max_model_calls après un 402/429/timeout.
                if budget is not None:
                    budget.reserve(fallback_messages, fallback_tokens, logical_call=False)
                response = await self._fallback.complete(
                    fallback_messages,
                    temperature=temperature,
                    max_tokens=fallback_tokens,
                    json_mode=json_mode,
                )
                duration_ms = int((time.monotonic() - fallback_started) * 1000)
                logger.info(
                    "llm_gateway provider=%s model=%s status=success duration_ms=%d fallback=true",
                    response.provider,
                    response.model,
                    duration_ms,
                )
                self._record_metrics(
                    response,
                    started=fallback_started,
                    status="fallback_success",
                    fallback=True,
                )
                self.last_response = response
                self.last_provider = response.provider
                # Keep the primary failure visible: a fallback response is
                # useful, but it is not equivalent to a healthy primary path.
                self.last_error = primary_failure
                self.last_fallback_used = True
                self._unavailable_until = 0.0
                self.last_success_at = datetime.now(UTC)
                if budget is not None:
                    budget.record(response, duration_ms=duration_ms)
                return response
            except Exception as fallback_error:
                logger.error(
                    "llm_gateway fallback=%s failed duration_ms=%d error=%s",
                    self._fallback.provider_name,
                    int((time.monotonic() - fallback_started) * 1000),
                    fallback_error,
                )
                self.last_error = f"{self._fallback.provider_name}: {fallback_error}"[:500]

        # This is a technical response, deliberately not a generated answer.
        # Callers can surface it as an outage without claiming cognition or
        # execution took place.
        self.last_response = LLMResponse(
            content="TESS est temporairement indisponible : aucun fournisseur LLM n'a pu répondre.",
            model="unavailable",
            provider="unavailable",
            fallback=True,
        )
        self.last_provider = "unavailable"
        self.last_fallback_used = True
        self._unavailable_until = time.monotonic() + 2.0
        self._record_metrics(
            self.last_response,
            started=started,
            status="failed",
            fallback=True,
            error=self.last_error,
        )
        return self.last_response

    def _unavailable_response(self, *, started: float) -> LLMResponse:
        """Return a bounded outage response without making another request."""
        response = LLMResponse(
            content="TESS est temporairement indisponible : aucun fournisseur LLM n'a pu répondre.",
            model="unavailable",
            provider="unavailable",
            fallback=True,
        )
        self.last_response = response
        self.last_provider = "unavailable"
        self.last_fallback_used = True
        self._record_metrics(
            response,
            started=started,
            status="cooldown",
            fallback=True,
            error=self.last_error,
        )
        return response

    def _budget_response(self, *, started: float, reason: str) -> LLMResponse:
        response = LLMResponse(
            content="Le contexte nécessaire dépasse le budget configuré.",
            model="unavailable", provider="unavailable", fallback=True,
        )
        self.last_error = reason
        self.last_response = response
        self.last_provider = "unavailable"
        self.last_fallback_used = True
        self._record_metrics(response, started=started, status="budget_exceeded", fallback=True, error=reason)
        return response

    async def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Stream the primary provider, falling back before emitting errors."""
        budget = current_budget()
        started = time.monotonic()
        primary_messages = messages
        if budget is not None:
            primary_messages = fit_messages_to_token_budget(
                messages,
                max_prompt_tokens=max(1, budget.max_provider_tokens - max(0, int(max_tokens or 0))),
            )
        if budget is not None:
            budget.reserve(primary_messages, max_tokens)
        try:
            chunks: list[str] = []
            provider = self._primary.provider_name
            model = "unknown"
            usage = None
            async for chunk in self._primary.stream(
                primary_messages, temperature=temperature, max_tokens=max_tokens, json_mode=json_mode
            ):
                provider, model = chunk.provider, chunk.model
                usage = chunk.usage or usage
                if chunk.content:
                    chunks.append(chunk.content)
                    yield chunk
                if chunk.done:
                    break
            if budget is not None:
                budget.record_stream(
                    provider=provider,
                    model=model,
                    completion_tokens=(usage.completion_tokens if usage else sum(len(item) for item in chunks) // 4),
                    usage=usage,
                    duration_ms=int((time.monotonic() - started) * 1000),
                )
            return
        except Exception as primary_error:
            self.last_error = f"{self._primary.provider_name}: {primary_error}"[:500]
            logger.warning("llm_gateway stream primary=%s failed error=%s", self._primary.provider_name, primary_error)
            if budget is not None:
                budget.release_failed_provider(primary_messages)
        if self._fallback is not None:
            fallback_tokens = self._fallback_max_tokens or max_tokens
            fallback_messages = messages
            if budget is not None:
                fallback_messages = fit_messages_to_token_budget(
                    messages,
                    max_prompt_tokens=max(1, budget.max_provider_tokens - max(0, int(fallback_tokens or 0))),
                )
            if budget is not None:
                # Même règle pour le flux : un fallback ne contourne pas le
                # plafond de tokens ; il reste autorisé dans la même opération
                # après l'échec du provider primaire.
                budget.reserve(fallback_messages, fallback_tokens, logical_call=False)
            fallback_started = time.monotonic()
            provider, model, usage = self._fallback.provider_name, "unknown", None
            chunks = []
            async for chunk in self._fallback.stream(
                fallback_messages, temperature=temperature, max_tokens=fallback_tokens, json_mode=json_mode
            ):
                provider, model = chunk.provider, chunk.model
                usage = chunk.usage or usage
                if chunk.content:
                    chunks.append(chunk.content)
                yield chunk
            if budget is not None:
                budget.record_stream(
                    provider=provider, model=model,
                    completion_tokens=(usage.completion_tokens if usage else sum(len(item) for item in chunks) // 4),
                    usage=usage, duration_ms=int((time.monotonic() - fallback_started) * 1000),
                )
            return
        raise RuntimeError(self.last_error or "Aucun fournisseur LLM disponible")


__all__ = ["LLMGateway"]
