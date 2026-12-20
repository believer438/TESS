"""Provider LLM explicite lorsqu'une configuration sélectionnée est incomplète."""

from __future__ import annotations

from core.intelligence.base import LLMProvider
from core.intelligence.types import LLMMessage, LLMResponse


class UnavailableLLMProvider(LLMProvider):
    """Échoue immédiatement sans appeler le réseau ni choisir un autre modèle."""

    def __init__(self, provider_name: str, reason: str) -> None:
        self._provider_name = provider_name
        self._reason = reason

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
        del messages, temperature, max_tokens, json_mode
        raise RuntimeError(
            f"LLM provider {self._provider_name} indisponible : {self._reason}."
        )


__all__ = ["UnavailableLLMProvider"]
