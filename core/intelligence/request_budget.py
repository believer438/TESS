"""Budget cognitif borné par requête, indépendant du fournisseur."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Iterator

from core.intelligence.prompt_budget import estimate_prompt_tokens
from core.intelligence.types import LLMMessage, LLMResponse, LLMUsage


class LLMBudgetExceeded(RuntimeError):
    """Aucun appel modèle supplémentaire n'est autorisé pour cette requête."""


@dataclass
class LLMRequestBudget:
    request_id: str
    # Une demande documentée peut nécessiter classification, recherche,
    # formulation finale et une seule reformulation de contrôle.
    max_model_calls: int = 4
    max_prompt_tokens: int = 12000
    max_completion_tokens: int = 1024
    # Hard per-provider envelope. The gateway may reduce the prompt before
    # sending it so prompt + requested completion never exceeds this limit.
    max_provider_tokens: int = 4096
    model_calls: int = 0
    # Number of logical cognition operations. A primary failure followed by
    # its configured provider fallback is one operation, not two turns of
    # reasoning. ``model_calls`` remains the observable provider-attempt count.
    logical_calls: int = 0
    estimated_prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    providers: list[str] = field(default_factory=list)
    models: list[str] = field(default_factory=list)
    blocked_calls: int = 0
    provider_failures: int = 0
    mission_id: str | None = None
    reported_prompt_tokens: int = 0
    priced_responses: int = 0
    successful_responses: int = 0
    calls: list[dict[str, object]] = field(default_factory=list)

    def reserve(
        self,
        messages: list[LLMMessage],
        max_tokens: int | None,
        *,
        logical_call: bool = True,
    ) -> None:
        prompt_tokens = estimate_prompt_tokens(messages)
        requested_output = max(0, int(max_tokens or 0))
        if logical_call and self.logical_calls >= self.max_model_calls:
            self.blocked_calls += 1
            raise LLMBudgetExceeded("max_model_calls atteint")
        if self.estimated_prompt_tokens + prompt_tokens > self.max_prompt_tokens:
            self.blocked_calls += 1
            raise LLMBudgetExceeded("max_prompt_tokens atteint")
        if self.completion_tokens + requested_output > self.max_completion_tokens:
            self.blocked_calls += 1
            raise LLMBudgetExceeded("max_completion_tokens atteint")
        if prompt_tokens + requested_output > self.max_provider_tokens:
            self.blocked_calls += 1
            raise LLMBudgetExceeded("provider_token_budget atteint")
        self.model_calls += 1
        if logical_call:
            self.logical_calls += 1
        self.estimated_prompt_tokens += prompt_tokens

    def release_failed_provider(self, messages: list[LLMMessage]) -> None:
        """Release prompt reservation after a provider failed before output."""
        prompt_tokens = estimate_prompt_tokens(messages)
        self.estimated_prompt_tokens = max(0, self.estimated_prompt_tokens - prompt_tokens)
        self.provider_failures += 1

    def record(self, response: LLMResponse, *, duration_ms: int | None = None) -> None:
        self._record_usage(response.provider, response.model, response.usage, duration_ms)
        self.completion_tokens += response.usage.completion_tokens
        if response.provider not in self.providers:
            self.providers.append(response.provider)
        if response.model not in self.models:
            self.models.append(response.model)

    def _record_usage(
        self, provider: str, model: str, usage: LLMUsage | None, duration_ms: int | None
    ) -> None:
        self.successful_responses += 1
        if usage is not None:
            self.reported_prompt_tokens += usage.prompt_tokens
            if usage.cost_usd is not None:
                self.priced_responses += 1
                self.cost_usd += usage.cost_usd
        if len(self.calls) < 64:
            self.calls.append({
                "provider": provider, "model": model, "duration_ms": duration_ms,
                "prompt_tokens": usage.prompt_tokens if usage else None,
                "completion_tokens": usage.completion_tokens if usage else None,
                "cost_usd": usage.cost_usd if usage else None,
            })

    def record_stream(
        self, *, provider: str, model: str, completion_tokens: int,
        usage: LLMUsage | None = None, duration_ms: int | None = None,
    ) -> None:
        self._record_usage(provider, model, usage, duration_ms)
        self.completion_tokens += max(0, completion_tokens)
        if provider not in self.providers:
            self.providers.append(provider)
        if model not in self.models:
            self.models.append(model)

    def snapshot(self) -> dict[str, object]:
        return {
            "request_id": self.request_id,
            "mission_id": self.mission_id,
            "model_calls": self.model_calls,
            "max_model_calls": self.max_model_calls,
            "logical_calls": self.logical_calls,
            "estimated_prompt_tokens": self.estimated_prompt_tokens,
            "reported_prompt_tokens": self.reported_prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cost_usd": round(self.cost_usd, 8),
            "cost_complete": (
                bool(self.successful_responses)
                and self.priced_responses == self.successful_responses
                and not self.provider_failures
            ),
            "calls": list(self.calls),
            "max_prompt_tokens": self.max_prompt_tokens,
            "max_completion_tokens": self.max_completion_tokens,
            "max_provider_tokens": self.max_provider_tokens,
            "providers": list(self.providers),
            "models": list(self.models),
            "blocked_calls": self.blocked_calls,
            "provider_failures": self.provider_failures,
        }


_CURRENT_BUDGET: ContextVar[LLMRequestBudget | None] = ContextVar(
    "tess_llm_request_budget", default=None
)


@contextmanager
def request_budget(request_id: str, **limits: int) -> Iterator[LLMRequestBudget]:
    budget = LLMRequestBudget(request_id=request_id, **limits)
    token = _CURRENT_BUDGET.set(budget)
    try:
        yield budget
    finally:
        _CURRENT_BUDGET.reset(token)


def current_budget() -> LLMRequestBudget | None:
    return _CURRENT_BUDGET.get()


__all__ = ["LLMBudgetExceeded", "LLMRequestBudget", "current_budget", "request_budget"]
