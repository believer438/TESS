"""Reasoning Agent — analyse explicable, bornée et sans exécution externe."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import AsyncEventBus
from core.intelligence.agents.reasoning import ReasoningLLMAgent
from core.security.input_safety import sanitize_untrusted_text
from core.types import RiskLevel

_URGENCY_MARKERS = ("urgence", "emergency", "incendie", "fire", "accident", "mort", "sang")
_QUESTION_MARKERS = ("pourquoi", "comment", "explique", "why", "how")
_CAUSAL_MARKERS = ("parce que", "car", "donc", "therefore", "because")


@dataclass
class ReasoningAgent(BaseAgent):
    """Transforme une demande en analyse structurée; il ne décide pas d'autoriser une action."""

    event_bus: AsyncEventBus | None = None
    reasoner: ReasoningLLMAgent | None = None
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self.reasoner = self.reasoner or ReasoningLLMAgent()
        self._definition = AgentDefinition(
            id="reasoning-agent", name="Reasoning Agent", domain="core",
            description="Raisonnement logique, inférence et résolution de problèmes.",
            permissions=["core:reason"], tools=["analyze", "infer"], scope=["core", "reasoning"],
            can=["classifier une intention", "extraire des entités", "évaluer l'urgence", "produire une analyse structurée"],
            cannot=["exécuter des actions externes", "contacter des services", "modifier des permissions"],
            # Les interrogatifs génériques ne sont pas des intentions d'agent:
            # « comment ça va ? » doit rester une conversation. Le LLM peut
            # toujours sélectionner le raisonnement lorsqu'une analyse réelle
            # est demandée.
            keywords=["expliquer"], risk_level="LOW",
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        try:
            text = sanitize_untrusted_text(input.intent, max_length=8000)
        except (TypeError, ValueError) as exc:
            return AgentHandleResult(agent_id=self.definition.id, status="REJECTED", message=str(exc), output={"reason": "invalid_input"})

        lower = text.lower()
        urgency = any(marker in lower for marker in _URGENCY_MARKERS)
        is_question = any(marker in lower for marker in _QUESTION_MARKERS) or "?" in text
        has_causal = any(marker in lower for marker in _CAUSAL_MARKERS)
        entities = self._extract_entities(text)
        context = {key: value for key, value in input.context.items() if key not in {"secrets", "credentials", "tokens"}}

        try:
            reasoning = await self.reasoner.reason(text, context=context)  # type: ignore[union-attr]
            confidence = min(1.0, max(0.0, float(reasoning.confidence)))
            steps = [{"step_id": step.step_id, "evidence": step.evidence} for step in reasoning.steps]
            conclusion = reasoning.conclusion
            provider = reasoning.provider
            fallback = reasoning.fallback
        except Exception:
            confidence = 0.55
            steps = [{"step_id": "step_1", "evidence": ["Analyse locale déterministe"]}]
            conclusion = "Analyse standard via l'orchestrateur."
            provider = "heuristic"
            fallback = True

        output: dict[str, Any] = {
            "conclusion": conclusion,
            "steps": steps,
            "reasoning_chain": [step["evidence"][0] for step in steps if step["evidence"]],
            "urgency_detected": urgency,
            "is_question": is_question,
            "has_causal_structure": has_causal,
            "entities": entities,
            "confidence": confidence,
            "provider": provider,
            "fallback": fallback,
            "uncertainty": "high" if confidence < 0.6 else "medium" if confidence < 0.8 else "low",
            "mission_id": input.mission_id,
        }
        await self.emit("agent.reasoning.completed", input.correlation_id, {"output": output, "mission_id": input.mission_id})
        return AgentHandleResult(agent_id=self.definition.id, status="ACCEPTED", message="Analyse de raisonnement terminée.", output=output)

    def _extract_entities(self, text: str) -> list[str]:
        patterns = [r"\b(?:incendie|fire|feu|fumée)\b", r"\b(?:ambulance|hôpital|hospital|médical|medical)\b", r"\b(?:maison|bâtiment|immeuble|rue|avenue)\b"]
        found: list[str] = []
        for pattern in patterns:
            for match in re.finditer(pattern, text.lower(), re.IGNORECASE):
                if match.group(0) not in found:
                    found.append(match.group(0))
        return found
