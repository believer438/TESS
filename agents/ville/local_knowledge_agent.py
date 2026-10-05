"""Agent de connaissance locale de Goma.

Cet agent reste strictement en lecture seule et passe par le service de ville
TESS. Il n'accède ni à une base externe ni à un connecteur directement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.city.service import CityKnowledgeService
from core.events.bus import AsyncEventBus


@dataclass
class LocalKnowledgeAgent(BaseAgent):
    """Recherche et résolution de repères locaux, sans effet externe."""

    event_bus: AsyncEventBus | None = None
    city_service: CityKnowledgeService = field(default_factory=CityKnowledgeService)
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="local-knowledge-agent",
            name="LocalKnowledgeAgent",
            domain="ville",
            description=(
                "Connaissance locale : alias de lieux, quartiers et repères "
                "de Goma, en lecture seule et avec provenance."
            ),
            permissions=["local:read"],
            tools=[
                "search_local_place",
                "resolve_alias",
                "get_neighborhood_info",
                "local_name_lookup",
            ],
            scope=["ville", "local_knowledge", "geo"],
            can=[
                "rechercher un lieu dans la connaissance locale",
                "résoudre un alias vers un lieu canonique",
                "retourner la confiance, les sources et la fraîcheur",
            ],
            cannot=[
                "accéder directement aux intégrations ou bases externes",
                "modifier la carte ou les données de la ville",
                "confirmer un achat, paiement, appel ou urgence",
                "exposer des secrets ou contourner les permissions",
            ],
            priority_handling=["P0", "P1", "P2", "P3", "P4"],
            risk_level="LOW",
            keywords=[
                "goma", "quartier", "chez", "alias", "repère",
                "connaissance locale", "nom local", "ruelle", "marché",
                "hôpital", "volcan", "katindo", "himbi",
            ],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def health(self) -> dict[str, str]:
        snapshot = self.city_service.snapshot()
        return {
            "status": "healthy",
            "details": f"Graphe local Goma opérationnel ({snapshot['node_count']} lieux)",
            "mode": str(snapshot["knowledge_mode"]),
        }

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        query = str(
            input.context.get("query")
            or input.context.get("text")
            or input.intent
            or ""
        ).strip()
        if not query or len(query) > 256:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="Recherche locale vide ou trop longue.",
                output={"validation_error": "query_length"},
            )

        action = str(input.context.get("action") or "search_local_place")
        if action in {"resolve_alias", "local_name_lookup"}:
            resolved = self.city_service.resolve(query)
            results = [resolved.model_dump(mode="json")] if resolved else []
        else:
            node_type = input.context.get("node_type")
            direct_results = [
                place.model_dump(mode="json")
                for place in self.city_service.search(query, node_type=node_type)
            ]
            # Les demandes naturelles contiennent souvent une phrase entière
            # (« où se trouve le quartier Katindo ? »). Chercher aussi les
            # noms connus dans cette phrase évite d'exiger une commande sèche.
            if direct_results:
                results = direct_results
            else:
                lowered = query.casefold()
                results = [
                    place.model_dump(mode="json")
                    for place in self.city_service.search("", node_type=node_type)
                    if place.name.casefold() in lowered
                    or any(alias.casefold() in lowered for alias in place.local_names)
                ]

        snapshot = self.city_service.snapshot()
        output: dict[str, Any] = {
            "query": query,
            "results": results,
            "result_count": len(results),
            "city": snapshot["city"],
            "mode": snapshot["knowledge_mode"],
            "source_policy": snapshot["source_policy"],
            "verified": bool(results),
            "warning": (
                "Connaissance locale semée Phase 0 ; vérifier une information "
                "critique auprès d'un service officiel."
            ),
        }
        await self.emit(
            "agent.ville.local_knowledge.completed",
            input.correlation_id,
            {
                "mission_id": input.mission_id,
                "query": query,
                "result_count": len(results),
                "mode": snapshot["knowledge_mode"],
            },
        )
        message = (
            f"{len(results)} lieu(x) trouvé(s) dans la connaissance locale de Goma."
            if results
            else "Je n'ai pas trouvé ce lieu dans la connaissance locale de Goma."
        )
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=message,
            output=output,
        )


local_knowledge_agent = LocalKnowledgeAgent()
