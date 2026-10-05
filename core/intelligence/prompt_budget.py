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
    separator_budget = 64
    content_budget = max(1, max_chars - separator_budget)
    user = messages[-1]
    user_budget = min(len(user.content), max(1200, content_budget // 3))
    remaining = content_budget - user_budget
    system = messages[0]
    prefix_budget = min(len(system.content), max(2400, remaining * 2 // 3))
    suffix_budget = max(0, remaining - prefix_budget)
    system_content = system.content
    if len(system_content) > prefix_budget + suffix_budget:
        system_content = system_content[:prefix_budget]
        if suffix_budget:
            system_content += "\n...[contexte réduit par budget]...\n" + system.content[-suffix_budget:]
    bounded = [system.model_copy(update={"content": system_content})]
    if len(messages) > 2:
        bounded.append(
            LLMMessage(
                role=messages[-2].role,
                content="Historique intermédiaire omis par le budget de contexte.",
            )
        )
    bounded.append(user.model_copy(update={"content": user.content[:user_budget]}))
    return bounded


__all__ = ["bound_messages", "estimate_prompt_tokens", "estimate_tokens"]
