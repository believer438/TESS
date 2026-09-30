"""IntentClassifierLLM — enrichit IntentEngine heuristique via LLM."""

from __future__ import annotations

import logging
from typing import Any

from core.intent.engine import IntentEngine
from core.intelligence.base import LLMProvider
from core.intelligence.factory import create_llm_provider
from core.intelligence.types import LLMMessage, LLMRole
from core.types.common import RiskLevel
from core.types.context_models import IntentResult, IntentSeverity

logger = logging.getLogger(__name__)

_INTENT_SYSTEM_PROMPT = """Tu es le classificateur d'intentions TESS pour Goma (RDC).
Analyse la demande utilisateur et réponds UNIQUEMENT en JSON avec:
intent_type, domain, risk_level (LOW|MEDIUM|HIGH|CRITICAL),
entities (liste), confidence (0-1), reasoning (courte phrase).
Ne propose jamais d'actions exécutées — classification seulement."""


class IntentClassifierLLM:
    """Combine IntentEngine heuristique + enrichissement LLM optionnel."""

    def __init__(
        self,
        intent_engine: IntentEngine | None = None,
        llm: LLMProvider | None = None,
    ) -> None:
        self._engine = intent_engine or IntentEngine()
        self._llm = llm or create_llm_provider()

    async def classify(self, text: str, *, resolved_text: str | None = None) -> IntentResult:
        baseline = self._engine.classify(text, resolved_text=resolved_text)
        try:
            llm_result = await self._llm.complete_json(
                [
                    LLMMessage(role=LLMRole.SYSTEM, content=_INTENT_SYSTEM_PROMPT),
                    LLMMessage(role=LLMRole.USER, content=resolved_text or text),
                ]
            )
        except Exception as exc:
            logger.debug("IntentClassifierLLM — LLM indisponible: %s", exc)
            return baseline

        if not llm_result.structured:
            return baseline

        return self._merge(baseline, llm_result.structured, llm_result.fallback)

    def classify_heuristic(self, text: str, *, resolved_text: str | None = None) -> IntentResult:
        return self._engine.classify(text, resolved_text=resolved_text)

    def _merge(
        self,
        baseline: IntentResult,
        llm_data: dict[str, Any],
        fallback: bool,
    ) -> IntentResult:
        # Un provider heuristique ne doit jamais dégrader une classification
        # métier déjà déterminée par les règles locales. Il n'a pas la
        # connaissance réelle du catalogue B-Market.
        intent_type = (
            baseline.intent_type
            if fallback
            else str(llm_data.get("intent_type") or baseline.intent_type)
        )
        domain = (
            baseline.classified_domain
            if fallback
            else str(llm_data.get("domain") or baseline.classified_domain)
        )
        risk_raw = str(llm_data.get("risk_level", baseline.risk_level.value)).upper()
        try:
            risk = RiskLevel[risk_raw]
        except KeyError:
            risk = baseline.risk_level

        llm_conf = float(llm_data.get("confidence", baseline.confidence))
        confidence = baseline.confidence if fallback else max(baseline.confidence, llm_conf)

        metadata = dict(baseline.metadata)
        metadata["llm_enriched"] = True
        metadata["llm_fallback"] = fallback
        metadata["llm_reasoning"] = llm_data.get("reasoning")
        metadata["llm_entities"] = llm_data.get("entities", [])

        agents = list(baseline.required_agents)
        if domain != baseline.classified_domain:
            domain_agents = self._engine.DOMAIN_AGENTS.get(domain)
            if domain_agents:
                agents = domain_agents

        return baseline.model_copy(
            update={
                "intent_type": intent_type,
                "classified_domain": domain,
                "risk_level": risk,
                "severity": self._engine._risk_to_severity(risk, domain),
                "confidence": min(confidence, 1.0),
                "required_agents": agents,
                "metadata": metadata,
            }
        )
