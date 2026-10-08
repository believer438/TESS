"""ReasoningLLMAgent — raisonnement multi-étapes."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from core.intelligence.base import LLMProvider
from core.intelligence.factory import create_llm_provider
from core.intelligence.types import LLMMessage, LLMRole, ReasoningResult, ReasoningStep

logger = logging.getLogger(__name__)

_REASONING_SYSTEM = """Tu es l'agent de raisonnement TESS.
Décompose le problème en étapes logiques courtes.
Réponds en JSON: { "steps": [{"thought": "...", "evidence": ["..."]}], "conclusion": "...", "confidence": 0.0-1.0 }
Ne prétends jamais qu'une action externe a été exécutée."""


class ReasoningLLMAgent:
    """Raisonnement multi-étapes avec fallback heuristique."""

    def __init__(self, llm: LLMProvider | None = None) -> None:
        self._llm = llm or create_llm_provider()

    async def reason(
        self,
        query: str,
        *,
        context: dict[str, Any] | None = None,
    ) -> ReasoningResult:
        context_block = ""
        if context:
            context_block = f"\nContexte autorisé: {context}"

        try:
            response = await self._llm.complete_json(
                [
                    LLMMessage(role=LLMRole.SYSTEM, content=_REASONING_SYSTEM),
                    LLMMessage(role=LLMRole.USER, content=f"{query}{context_block}"),
                ]
            )
        except Exception as exc:
            logger.debug("ReasoningLLMAgent — erreur LLM: %s", exc)
            return self._unavailable_reason()

        if response.structured:
            return self._from_structured(response.structured, response.provider, response.fallback)

        return self._unavailable_reason()

    def _from_structured(
        self,
        data: dict[str, Any],
        provider: str,
        fallback: bool,
    ) -> ReasoningResult:
        steps: list[ReasoningStep] = []
        for idx, raw in enumerate(data.get("steps", []), start=1):
            steps.append(
                ReasoningStep(
                    step_id=f"step_{idx}",
                    thought=str(raw.get("thought", "")),
                    evidence=[str(e) for e in raw.get("evidence", [])],
                )
            )
        if not steps:
            steps = [ReasoningStep(step_id="step_1", thought=str(data.get("conclusion", "")))]
        return ReasoningResult(
            conclusion=str(data.get("conclusion", "")),
            steps=steps,
            confidence=float(data.get("confidence", 0.6)),
            provider=provider,
            fallback=fallback,
        )

    def _unavailable_reason(self) -> ReasoningResult:
        """Refuse de simuler un raisonnement sans modèle cognitif."""
        return ReasoningResult(
            conclusion="",
            steps=[],
            confidence=0.0,
            provider=str(getattr(self._llm, "provider_name", "unavailable")),
            fallback=True,
        )

    async def reason_chain_id(self, query: str, **kwargs: Any) -> ReasoningResult:
        result = await self.reason(query, **kwargs)
        if result.fallback and not result.steps:
            return result
        chain_id = f"rsn_{uuid.uuid4().hex[:10]}"
        result.steps.insert(0, ReasoningStep(step_id=chain_id, thought="Chaîne de raisonnement initiée."))
        return result
