"""Budget cognitif borné par requête, indépendant du fournisseur."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Iterator

from core.intelligence.prompt_budget import estimate_prompt_tokens
from core.intelligence.types import LLMMessage, LLMResponse


class LLMBudgetExceeded(RuntimeError):
    """Aucun appel modèle supplémentaire n'est autorisé pour cette requête."""


@dataclass
class LLMRequestBudget:
    request_id: str
    # Une demande documentée peut nécessiter classification, recherche,
    # formulation finale et une seule reformulation de contrôle.
    max_model_calls: int = 4
    max_prompt_tokens: int = 4500
    max_completion_tokens: int = 768
    # Hard per-provider envelope. The gateway may reduce the prompt before
    # sending it so prompt + requested completion never exceeds this limit.
    max_provider_tokens: int = 400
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

    def record(self, response: LLMResponse) -> None:
        self.completion_tokens += response.usage.completion_tokens
        if response.usage.cost_usd is not None:
            self.cost_usd += response.usage.cost_usd
        if response.provider not in self.providers:
            self.providers.append(response.provider)
        if response.model not in self.models:
            self.models.append(response.model)

    def record_stream(self, *, provider: str, model: str, completion_tokens: int) -> None:
        self.completion_tokens += max(0, completion_tokens)
        if provider not in self.providers:
            self.providers.append(provider)
        if model not in self.models:
            self.models.append(model)

    def snapshot(self) -> dict[str, object]:
        return {
            "request_id": self.request_id,
            "model_calls": self.model_calls,
            "max_model_calls": self.max_model_calls,
            "logical_calls": self.logical_calls,
            "estimated_prompt_tokens": self.estimated_prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cost_usd": round(self.cost_usd, 8),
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
def request_budget(request_id: str) -> Iterator[LLMRequestBudget]:
    budget = LLMRequestBudget(request_id=request_id)
    token = _CURRENT_BUDGET.set(budget)
    try:
        yield budget
    finally:
        _CURRENT_BUDGET.reset(token)


def current_budget() -> LLMRequestBudget | None:
    return _CURRENT_BUDGET.get()


__all__ = ["LLMBudgetExceeded", "LLMRequestBudget", "current_budget", "request_budget"]
