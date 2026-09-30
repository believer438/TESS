"""Medical Agent — triage et orientation santé."""

from __future__ import annotations

from dataclasses import dataclass, field

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import AsyncEventBus

_CRITICAL_SYMPTOMS = ("inconscient", "hémorragie", "hemorragie", "arrêt cardiaque", "ne respire pas")
_HIGH_SYMPTOMS = ("douleur poitrine", "difficulté respirer", "convulsion", "sang")


@dataclass
class MedicalAgent(BaseAgent):
    event_bus: AsyncEventBus | None = None
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="medical-agent",
            name="Medical Agent",
            domain="medical",
            description="Urgences médicales, orientation santé et hôpitaux.",
            permissions=["medical:*"],
            tools=["triage", "find_hospital", "request_ambulance"],
            scope=["medical", "emergency"],
            can=[
                "effectuer un triage textuel",
                "suggérer un établissement de santé",
                "préparer une demande d'ambulance",
            ],
            cannot=[
                "poser un diagnostic médical définitif",
                "confirmer un appel ambulance sans validation",
                "accéder aux dossiers médicaux externes",
            ],
            priority_handling=["P0", "P1", "P2"],
            keywords=["médical", "medical", "ambulance", "hôpital", "hospital", "santé", "malade"],
            risk_level="CRITICAL",
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        action = str(input.context.get("action", "triage"))
        text = input.intent.lower()

        if action == "triage":
            severity = self._assess_severity(text)
            output = {
                "severity": severity,
                "recommend_ambulance": severity in ("HIGH", "CRITICAL"),
                "first_aid_hints": self._first_aid_hints(severity),
                "data_minimization": True,
            }
            message = f"Triage terminé — gravité: {severity}."

        elif action == "find_hospital":
            location = input.context.get("location", "Goma")
            output = {
                "hospitals": [
                    {"name": "Hôpital Général de Référence", "distance_km": 2.1, "location": location},
                    {"name": "Clinique Virunga", "distance_km": 3.4, "location": location},
                ],
                "mock": True,
            }
            message = "Établissements de santé suggérés (mock Phase 0)."

        elif action == "request_ambulance":
            severity = input.context.get("triage_severity", "HIGH")
            output = {
                "prepared": True,
                "confirmation_required": True,
                "tool": "request_ambulance",
                "severity": severity,
                "status": "WAITING_APPROVAL",
                "note": "Phase 0 — aucun appel réel effectué.",
            }
            message = "Demande d'ambulance préparée — confirmation requise."
        else:
            output = {"action": action, "handled": False}
            message = f"Action non reconnue: {action}"

        await self.emit(
            f"agent.medical.{action}",
            input.correlation_id,
            {"output": output, "mission_id": input.mission_id},
        )

        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=message,
            output=output,
        )

    def _assess_severity(self, text: str) -> str:
        if any(s in text for s in _CRITICAL_SYMPTOMS):
            return "CRITICAL"
        if any(s in text for s in _HIGH_SYMPTOMS):
            return "HIGH"
        if any(k in text for k in ("urgence", "emergency", "ambulance")):
            return "HIGH"
        return "MEDIUM"

    def _first_aid_hints(self, severity: str) -> list[str]:
        if severity == "CRITICAL":
            return ["Appeler les secours", "Vérifier respiration et pouls", "Ne pas déplacer sauf danger immédiat"]
        if severity == "HIGH":
            return ["Maintenir la personne au calme", "Surveiller l'état", "Préparer localisation exacte"]
        return ["Surveiller les symptômes", "Consulter un professionnel si aggravation"]
