"""Location Agent — localisation et proximité (domaine urgence)."""

from __future__ import annotations

from dataclasses import dataclass, field

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import AsyncEventBus


@dataclass
class LocationAgent(BaseAgent):
    event_bus: AsyncEventBus | None = None
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="location-agent",
            name="Location Agent",
            domain="emergency",
            description="Localisation utilisateur, navigation et proximité pour urgences.",
            permissions=["location:read"],
            tools=["get_user_location", "calculate_route", "nearby_search"],
            scope=["emergency", "mapping", "location"],
            can=[
                "résoudre une localisation depuis le contexte session",
                "calculer un itinéraire mock",
                "rechercher des POI à proximité",
            ],
            cannot=[
                "accéder au GPS sans consentement explicite",
                "partager la localisation sans permission location:read",
                "contacter des services externes directement",
            ],
            keywords=["où", "navigation", "localisation", "proximité", "location"],
            risk_level="LOW",
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        action = str(input.context.get("action", "get_user_location"))
        user_permissions = list(input.context.get("user_permissions", []))
        required = list(input.context.get("required_permissions", ["location:read"]))

        if not self._has_permission(user_permissions, required):
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="Permission location:read requise.",
                output={"consent_required": True},
            )

        coords = input.context.get("coordinates") or {"lat": -1.678, "lng": 29.221, "label": "Goma, RDC"}
        location_label = str(coords.get("label", "Goma, RDC"))

        if action == "get_user_location":
            output = {
                "location": location_label,
                "coordinates": coords,
                "accuracy_m": input.context.get("accuracy_m", 50),
                "source": "session_context",
            }
            message = f"Localisation résolue: {location_label}."
        elif action == "calculate_route":
            output = {
                "origin": location_label,
                "destination": input.context.get("destination", "Hôpital"),
                "distance_km": 2.3,
                "eta_minutes": 8,
                "mock": True,
            }
            message = "Itinéraire calculé (mock)."
        elif action == "nearby_search":
            output = {
                "query": input.context.get("query", "hôpital"),
                "results": [
                    {"name": "Hôpital Général", "distance_km": 1.2},
                    {"name": "Pharmacie Centrale", "distance_km": 0.5},
                ],
            }
            message = "POI à proximité trouvés."
        else:
            output = {"action": action, "handled": False}
            message = f"Action non reconnue: {action}"

        await self.emit(
            f"agent.location.{action}",
            input.correlation_id,
            {"output": output, "mission_id": input.mission_id},
        )

        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=message,
            output={**output, "location": location_label},
        )

    def _has_permission(self, granted: list[str], required: list[str]) -> bool:
        if not required:
            return True
        g = set(granted)
        for perm in required:
            domain = perm.split(":")[0]
            if perm in g or f"{domain}:*" in g or "admin:*" in g:
                continue
            return False
        return True
