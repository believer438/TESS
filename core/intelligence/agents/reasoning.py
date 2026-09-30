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
            return self._heuristic_reason(query)

        if response.structured:
            return self._from_structured(response.structured, response.provider, response.fallback)

        return self._heuristic_reason(query)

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

    def _heuristic_reason(self, query: str) -> ReasoningResult:
        lower = query.lower()
        steps: list[ReasoningStep] = [
            ReasoningStep(step_id="step_1", thought="Analyse du texte utilisateur."),
        ]
        if any(k in lower for k in ("urgence", "incendie", "fire")):
            steps.append(
                ReasoningStep(
                    step_id="step_2",
                    thought="Signal d'urgence détecté — escalade recommandée.",
                    evidence=["keyword:urgence"],
                )
            )
            conclusion = "Situation potentiellement critique — vérifier policy et agents d'urgence."
            confidence = 0.75
        elif "?" in query or any(k in lower for k in ("pourquoi", "comment")):
            steps.append(
                ReasoningStep(step_id="step_2", thought="Demande explicative — recherche contextuelle.")
            )
            conclusion = "Réponse informationnelle recommandée avec sources si disponibles."
            confidence = 0.65
        else:
            conclusion = "Traitement standard via orchestrateur."
            confidence = 0.55

        return ReasoningResult(
            conclusion=conclusion,
            steps=steps,
            confidence=confidence,
            provider="heuristic",
            fallback=True,
        )

    async def reason_chain_id(self, query: str, **kwargs: Any) -> ReasoningResult:
        result = await self.reason(query, **kwargs)
        chain_id = f"rsn_{uuid.uuid4().hex[:10]}"
        result.steps.insert(0, ReasoningStep(step_id=chain_id, thought="Chaîne de raisonnement initiée."))
        return result
