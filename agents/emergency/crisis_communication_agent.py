"""Crisis Communication Agent — messages de crise et coordination publique."""

from __future__ import annotations

from dataclasses import dataclass, field

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import AsyncEventBus


@dataclass
class CrisisCommunicationAgent(BaseAgent):
    event_bus: AsyncEventBus | None = None
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="crisis-communication-agent",
            name="Crisis Communication Agent",
            domain="emergency",
            description="Communication de crise, messages institutionnels et coordination.",
            permissions=["emergency:crisis_comms"],
            tools=["broadcast_alert", "draft_public_statement", "coordinate_stakeholders"],
            scope=["emergency", "crisis"],
            can=[
                "rédiger un message de crise calibré",
                "proposer une diffusion multi-canal",
                "coordonner les parties prenantes internes",
            ],
            cannot=[
                "diffuser des informations non vérifiées comme confirmées",
                "contacter des médias sans validation",
                "minimiser une situation P0",
            ],
            priority_handling=["P0", "P1"],
            keywords=["crise", "crisis", "alerte publique", "communication institutionnelle"],
            risk_level="CRITICAL",
            has_mini_orchestrator=False,
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        action = str(input.context.get("action", "draft_public_statement"))
        incident_type = str(input.context.get("incident_type", "general"))

        if action == "draft_public_statement":
            output = {
                "statement": self._draft_statement(incident_type, input.intent),
                "tone": "factual_cautious",
                "requires_validation": True,
            }
            message = "Ébauche de communication de crise rédigée."
        elif action == "broadcast_alert":
            output = {
                "channels": ["push", "sms_institutional"],
                "prepared": True,
                "confirmation_required": True,
                "status": "WAITING_APPROVAL",
                "note": "Phase 0 — diffusion non exécutée.",
            }
            message = "Alerte de crise préparée — validation requise."
        elif action == "coordinate_stakeholders":
            output = {
                "stakeholders": ["emergency-agent", "security-agent", "audit-agent"],
                "coordination_mode": "parallel_notify",
                "delegated_to": ["emergency-agent"],
            }
            message = "Coordination des parties prenantes initiée."
            await self.emit(
                "crisis.stakeholders.coordinated",
                input.correlation_id,
                {"stakeholders": output["stakeholders"], "mission_id": input.mission_id},
            )
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="DELEGATED",
                message=message,
                delegated_to=output["stakeholders"],
                output=output,
            )
        else:
            output = {"action": action, "handled": False}
            message = f"Action non reconnue: {action}"

        await self.emit(
            f"agent.crisis_comms.{action}",
            input.correlation_id,
            {"output": output, "mission_id": input.mission_id},
        )

        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=message,
            output=output,
        )

    def _draft_statement(self, incident_type: str, intent: str) -> str:
        if incident_type == "fire":
            return (
                "TESS signale un incident incendie en cours de traitement. "
                "Les autorités compétentes sont contactées selon les protocoles. "
                "Évitez la zone concernée et suivez les consignes locales."
            )
        if incident_type == "medical":
            return (
                "TESS traite une urgence médicale signalée. "
                "Les services de santé sont orientés selon la gravité évaluée. "
                "Restez disponible pour toute information complémentaire."
            )
        return f"TESS confirme la prise en charge d'une situation d'urgence. Contexte: {intent[:100]}"
