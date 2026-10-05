"""Agent de cartographie locale de Goma, en lecture seule."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.city.service import CityKnowledgeService
from core.events.bus import AsyncEventBus


@dataclass
class MappingAgent(BaseAgent):
    """Géocode des lieux connus sans inventer de résultat externe."""

    event_bus: AsyncEventBus | None = None
    city_service: CityKnowledgeService = field(default_factory=CityKnowledgeService)
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="mapping-agent",
            name="MappingAgent",
            domain="ville",
            description="Cartographie et géocodage des lieux connus de Goma.",
            permissions=["mapping:read"],
            tools=["geocode", "search_poi", "get_map_tile", "reverse_geocode"],
            scope=["ville", "mapping", "geo"],
            can=[
                "géocoder un lieu présent dans le graphe local",
                "retourner des coordonnées et une provenance",
                "signaler honnêtement un lieu inconnu",
            ],
            cannot=[
                "interroger directement une base externe",
                "inventer une adresse ou une coordonnée",
                "modifier la carte ou déclencher une action externe",
            ],
            risk_level="LOW",
            keywords=[
                "carte", "map", "lieu", "adresse", "géolocalisation",
                "poi", "quartier", "géographie", "coordonnées",
            ],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def health(self) -> dict[str, str]:
        snapshot = self.city_service.snapshot()
        return {
            "status": "healthy",
            "details": f"Cartographie locale Goma opérationnelle ({snapshot['node_count']} lieux)",
            "mode": str(snapshot["knowledge_mode"]),
        }

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        query = str(
            input.context.get("query")
            or input.context.get("destination")
            or input.context.get("text")
            or input.intent
            or ""
        ).strip()
        if not query or len(query) > 256:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="Requête cartographique vide ou trop longue.",
                output={"validation_error": "query_length"},
            )

        node_type = input.context.get("node_type")
        places = self.city_service.search(query, node_type=node_type)
        if not places:
            lowered = query.casefold()
            places = [
                place
                for place in self.city_service.search("", node_type=node_type)
                if place.name.casefold() in lowered
                or any(alias.casefold() in lowered for alias in place.local_names)
            ]
        results = [place.model_dump(mode="json") for place in places]
        snapshot = self.city_service.snapshot()
        output: dict[str, Any] = {
            "query": query,
            "results": results,
            "result_count": len(results),
            "city": snapshot["city"],
            "mode": snapshot["knowledge_mode"],
            "source_policy": snapshot["source_policy"],
            "verified": bool(results),
        }
        await self.emit(
            "agent.ville.mapping.completed",
            input.correlation_id,
            {"mission_id": input.mission_id, "query": query, "result_count": len(results)},
        )
        message = (
            f"{len(results)} lieu(x) géocodé(s) dans la connaissance locale de Goma."
            if results
            else "Je ne peux pas géocoder ce lieu avec les données locales disponibles."
        )
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=message,
            output=output,
        )


mapping_agent = MappingAgent()
