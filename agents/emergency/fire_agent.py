"""Fire Agent — classification incendie et coordination pompiers."""

from __future__ import annotations

from dataclasses import dataclass, field

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import AsyncEventBus

_FIRE_KEYWORDS = ("incendie", "fire", "feu", "fumée", "flamme", "brûle")


@dataclass
class FireAgent(BaseAgent):
    event_bus: AsyncEventBus | None = None
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="fire-agent",
            name="Fire Agent",
            domain="emergency",
            description="Incendies, évacuation et coordination pompiers.",
            permissions=["emergency:fire"],
            tools=["report_fire", "evacuation_plan", "contact_fire_department"],
            scope=["emergency", "fire"],
            can=[
                "classifier un incident incendie",
                "proposer un plan d'évacuation",
                "préparer une alerte pompiers (confirmation requise)",
            ],
            cannot=[
                "confirmer un appel aux pompiers sans validation utilisateur",
                "accéder directement aux services externes",
                "minimiser la gravité d'un incendie actif",
            ],
            priority_handling=["P0"],
            keywords=["incendie", "fire", "feu", "pompier", "fumée"],
            risk_level="CRITICAL",
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        action = str(input.context.get("action", "classify_incident"))
        text = input.intent.lower()

        if action == "classify_incident":
            is_fire = any(k in text for k in _FIRE_KEYWORDS)
            severity = "CRITICAL" if is_fire else "LOW"
            output = {
                "incident_type": "fire" if is_fire else "unknown",
                "severity": severity,
                "evacuation_recommended": is_fire,
                "classification_confidence": 0.9 if is_fire else 0.4,
            }
            message = "Incident incendie classifié." if is_fire else "Aucun signal incendie clair."

        elif action == "contact_fire_department":
            location = input.context.get("location", "localisation inconnue")
            output = {
                "prepared": True,
                "confirmation_required": True,
                "tool": "contact_fire_department",
                "location": location,
                "status": "WAITING_APPROVAL",
                "note": "Phase 0 — aucun appel réel effectué.",
            }
            message = "Alerte pompiers préparée — confirmation utilisateur requise."

        elif action == "evacuation_plan":
            output = {
                "steps": [
                    "Quitter le bâtiment par la sortie la plus proche",
                    "Ne pas utiliser les ascenseurs",
                    "Rassembler au point de rassemblement",
                    "Signaler toute personne manquante",
                ],
                "priority": "P0",
            }
            message = "Plan d'évacuation généré."
        else:
            output = {"action": action, "handled": False}
            message = f"Action non reconnue: {action}"

        await self.emit(
            f"agent.fire.{action}",
            input.correlation_id,
            {"output": output, "mission_id": input.mission_id},
        )

        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=message,
            output=output,
        )
