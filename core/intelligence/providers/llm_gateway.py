"""Failover LLM Gateway — provider-neutral cognitive entry point."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime

from core.intelligence.base import LLMProvider
from core.intelligence.types import LLMMessage, LLMResponse

logger = logging.getLogger(__name__)


class LLMGateway(LLMProvider):
    """Route chaque génération vers le primaire puis le fallback configuré.

    Les couches de cognition ne connaissent que ce contrat. Un provider ne
    peut donc pas être appelé directement par l'orchestrateur ou un agent.
    """

    def __init__(self, primary: LLMProvider, fallback: LLMProvider | None = None) -> None:
        self._primary = primary
        self._fallback = fallback
        self.last_response: LLMResponse | None = None
        self.last_error: str | None = None
        self.last_provider: str | None = None
        self.last_success_at: datetime | None = None

    @property
    def provider_name(self) -> str:
        return "llm-gateway"

    @property
    def runtime_status(self) -> str:
        """Observed health without issuing a new provider request."""
        if self.last_response is None:
            return "UNKNOWN"
        return "UP" if not self.last_response.fallback else "DEGRADED"

    def health_snapshot(self) -> dict[str, str | None]:
        return {
            "status": self.runtime_status,
            "provider": self.last_provider or self.provider_name,
            "last_success_at": self.last_success_at.isoformat() if self.last_success_at else None,
            "last_error": self.last_error,
        }

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        started = time.monotonic()
        try:
            response = await self._primary.complete(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
            )
            logger.info(
                "llm_gateway provider=%s model=%s status=success duration_ms=%d fallback=false",
                response.provider,
                response.model,
                int((time.monotonic() - started) * 1000),
            )
            self.last_response = response
            self.last_provider = response.provider
            self.last_error = None
            self.last_success_at = datetime.now(UTC)
            return response
        except Exception as primary_error:
            logger.warning(
                "llm_gateway primary=%s failed duration_ms=%d error=%s",
                self._primary.provider_name,
                int((time.monotonic() - started) * 1000),
                primary_error,
            )
            self.last_error = f"{self._primary.provider_name}: {primary_error}"[:500]

        if self._fallback is not None:
            fallback_started = time.monotonic()
            try:
                response = await self._fallback.complete(
                    messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=json_mode,
                )
                logger.info(
                    "llm_gateway provider=%s model=%s status=success duration_ms=%d fallback=true",
                    response.provider,
                    response.model,
                    int((time.monotonic() - fallback_started) * 1000),
                )
                self.last_response = response
                self.last_provider = response.provider
                self.last_error = None
                self.last_success_at = datetime.now(UTC)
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
        return self.last_response


__all__ = ["LLMGateway"]
