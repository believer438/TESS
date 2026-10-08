"""Reasoning Agent — façade bornée devant le raisonneur LLM."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import AsyncEventBus
from core.intelligence.agents.reasoning import ReasoningLLMAgent
from core.security.input_safety import sanitize_untrusted_text


@dataclass
class ReasoningAgent(BaseAgent):
    """Expose le raisonnement validé sans interpréter le langage localement."""

    event_bus: AsyncEventBus | None = None
    reasoner: ReasoningLLMAgent | None = None
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self.reasoner = self.reasoner or ReasoningLLMAgent()
        self._definition = AgentDefinition(
            id="reasoning-agent",
            name="Reasoning Agent",
            domain="core",
            description="Raisonnement structuré produit par le modèle cognitif.",
            permissions=["core:reason"],
            tools=["analyze", "infer"],
            scope=["core", "reasoning"],
            can=["produire une analyse structurée"],
            cannot=[
                "exécuter des actions externes",
                "contacter des services",
                "modifier des permissions",
            ],
            risk_level="LOW",
            keywords=[],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        try:
            text = sanitize_untrusted_text(input.intent, max_length=8000)
        except (TypeError, ValueError) as exc:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message=str(exc),
                output={"reason": "invalid_input"},
            )
        if not text.strip():
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="Une demande de raisonnement non vide est nécessaire.",
                output={"reason": "empty_input"},
            )

        context = {
            key: value
            for key, value in (input.context or {}).items()
            if key not in {"secrets", "credentials", "tokens"}
        }
        try:
            reasoning = await self.reasoner.reason(text, context=context)  # type: ignore[union-attr]
        except Exception:
            reasoning = None

        if reasoning is None or reasoning.fallback or (
            not reasoning.conclusion.strip() and not reasoning.steps
        ):
            output = {
                "conclusion": "",
                "steps": [],
                "confidence": 0.0,
                "provider": getattr(reasoning, "provider", "unavailable"),
                "fallback": True,
                "mission_id": input.mission_id,
            }
            await self.emit(
                "agent.reasoning.unavailable",
                input.correlation_id,
                {"output": output, "mission_id": input.mission_id},
            )
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="UNAVAILABLE",
                message="Aucun modèle cognitif n’est disponible pour raisonner.",
                output=output,
            )

        steps = [
            {
                "step_id": step.step_id,
                "evidence": list(step.evidence),
            }
            for step in reasoning.steps
        ]
        output: dict[str, Any] = {
            "conclusion": reasoning.conclusion,
            "steps": steps,
            "reasoning_chain": [
                evidence
                for step in steps
                for evidence in step["evidence"]
            ],
            "confidence": min(1.0, max(0.0, float(reasoning.confidence))),
            "provider": reasoning.provider,
            "fallback": False,
            "mission_id": input.mission_id,
        }
        await self.emit(
            "agent.reasoning.completed",
            input.correlation_id,
            {"output": output, "mission_id": input.mission_id},
        )
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message="Analyse produite par le modèle cognitif.",
            output=output,
        )
