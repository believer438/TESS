"""Budgets de contexte appliqués avant tout appel de génération."""

from __future__ import annotations

from core.intelligence.types import LLMMessage


def estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4) if text else 0


def estimate_prompt_tokens(messages: list[LLMMessage]) -> int:
    return sum(estimate_tokens(message.content) + 4 for message in messages)


def bound_messages(messages: list[LLMMessage], *, max_chars: int) -> list[LLMMessage]:
    """Conserve le contrat système et le message courant dans une enveloppe fixe."""
    if max_chars <= 0 or sum(len(item.content) for item in messages) <= max_chars:
        return messages
    if not messages:
        return []
    if len(messages) == 1:
        return [messages[0].model_copy(update={"content": messages[0].content[:max_chars]})]
    middle_marker = "Historique intermédiaire omis par le budget de contexte."
    separator_budget = len(middle_marker) if len(messages) > 2 else 0
    content_budget = max(1, max_chars - separator_budget)
    user = messages[-1]
    # Never impose a fixed minimum larger than the requested envelope. The
    # previous 1,200/2,400-character floors could make a 400-token provider
    # budget impossible to satisfy and block the fallback before its call.
    user_budget = min(len(user.content), max(1, content_budget * 3 // 5))
    remaining = max(1, content_budget - user_budget)
    system = messages[0]
    system_budget = min(len(system.content), remaining)
    system_content = system.content[:system_budget]
    bounded = [system.model_copy(update={"content": system_content})]
    if len(messages) > 2:
        bounded.append(
            LLMMessage(
                role=messages[-2].role,
                content=middle_marker,
            )
        )
    bounded.append(user.model_copy(update={"content": user.content[:user_budget]}))
    return bounded


def fit_messages_to_token_budget(
    messages: list[LLMMessage],
    *,
    max_prompt_tokens: int,
) -> list[LLMMessage]:
    """Reduce a structured context while preserving system and current user input.

    This is a contract-aware reduction, not a raw slice: ``bound_messages``
    keeps the first system instructions and the current user turn, while any
    middle history is explicitly marked as omitted.
    """
    if not messages or max_prompt_tokens <= 0:
        return messages
    if estimate_prompt_tokens(messages) <= max_prompt_tokens:
        return messages

    # The estimator is intentionally conservative (roughly four characters
    # per token plus message overhead). Binary search the smallest character
    # envelope that satisfies the provider's hard prompt budget.
    low, high = 128, max(128, sum(len(item.content) for item in messages))
    best: list[LLMMessage] | None = None
    while low <= high:
        middle = (low + high) // 2
        candidate = bound_messages(messages, max_chars=middle)
        if estimate_prompt_tokens(candidate) <= max_prompt_tokens:
            best = candidate
            low = middle + 1
        else:
            high = middle - 1
    if best is not None:
        return best

    # A minimal valid envelope is still preferable to sending an oversized
    # prompt or dropping the current request entirely.
    return bound_messages(messages, max_chars=128)


__all__ = [
    "bound_messages",
    "estimate_prompt_tokens",
    "estimate_tokens",
    "fit_messages_to_token_budget",
]
