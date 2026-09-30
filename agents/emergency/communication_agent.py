"""Communication Agent — notifications et messagerie."""

from __future__ import annotations

from dataclasses import dataclass, field

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import AsyncEventBus


@dataclass
class CommunicationAgent(BaseAgent):
    event_bus: AsyncEventBus | None = None
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="communication-agent",
            name="Communication Agent",
            domain="emergency",
            description="Notifications, SMS et messagerie pour le domaine urgence.",
            permissions=["communication:send"],
            tools=["send_sms", "push_notification", "make_call"],
            scope=["emergency", "communication"],
            can=[
                "préparer une notification push",
                "composer un SMS d'information",
                "planifier un appel (confirmation requise)",
            ],
            cannot=[
                "envoyer des messages sans policy",
                "contacter des numéros non autorisés",
                "confirmer un appel sans validation utilisateur",
            ],
            keywords=["notification", "sms", "message", "contacter", "appeler"],
            risk_level="HIGH",
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        action = str(input.context.get("action", "push_notification"))
        workflow = str(input.context.get("workflow", ""))

        if action == "push_notification":
            title = "Alerte TESS"
            body = self._compose_body(workflow, input.intent)
            output = {
                "channel": "push",
                "title": title,
                "body": body,
                "prepared": True,
                "sent": False,
                "note": "Phase 0 — notification préparée, non envoyée.",
            }
            message = "Notification push préparée."
        elif action == "send_sms":
            output = {
                "channel": "sms",
                "confirmation_required": True,
                "status": "WAITING_APPROVAL",
                "note": "Phase 0 — SMS non envoyé.",
            }
            message = "SMS préparé — confirmation requise."
        elif action == "make_call":
            output = {
                "channel": "voice",
                "confirmation_required": True,
                "status": "WAITING_APPROVAL",
                "note": "Phase 0 — aucun appel réel.",
            }
            message = "Appel préparé — confirmation requise."
        else:
            output = {"action": action, "handled": False}
            message = f"Action non reconnue: {action}"

        await self.emit(
            f"agent.communication.{action}",
            input.correlation_id,
            {"output": output, "mission_id": input.mission_id},
        )

        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=message,
            output=output,
        )

    def _compose_body(self, workflow: str, intent: str) -> str:
        if workflow == "fire_incident":
            return "Incident incendie signalé. Suivez les consignes d'évacuation. Les secours sont en préparation."
        if workflow == "medical_emergency":
            return "Urgence médicale en cours de traitement. Restez joignable."
        return f"TESS a reçu votre demande: {intent[:80]}"
