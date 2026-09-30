"""Service applicatif de connaissance locale — Goma.

Les agents passent par cette façade : ils ne lisent aucune intégration externe.
Chaque résultat expose sa confiance, ses sources et son statut de fraîcheur.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from core.knowledge.local_graph import GomaLocalGraph, GraphNode, NodeType, get_local_graph


class CityPlaceResult(BaseModel):
    node_id: str
    node_type: str
    name: str
    local_names: list[str] = Field(default_factory=list)
    latitude: float | None = None
    longitude: float | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    sources: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    city: str = "Goma"
    freshness: str = "PHASE0_SEED"
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CityKnowledgeService:
    """Point d'accès unique à la connaissance locale de la ville."""

    city = "Goma"

    def __init__(self, graph: GomaLocalGraph | None = None) -> None:
        self.graph = graph or get_local_graph()

    @staticmethod
    def _to_result(node: GraphNode) -> CityPlaceResult:
        return CityPlaceResult(
            node_id=node.node_id,
            node_type=node.node_type.value,
            name=node.name,
            local_names=list(node.local_names),
            latitude=node.lat,
            longitude=node.lon,
            attributes=dict(node.attributes),
            sources=list(node.sources),
            confidence=node.confidence,
        )

    def search(
        self,
        query: str = "",
        *,
        node_type: str | None = None,
        min_confidence: float = 0.0,
    ) -> list[CityPlaceResult]:
        parsed_type = NodeType(node_type) if node_type else None
        return [
            self._to_result(node)
            for node in self.graph.search(
                query,
                node_type=parsed_type,
                min_confidence=min_confidence,
            )
        ]

    def get(self, node_id: str) -> CityPlaceResult | None:
        node = self.graph.get_node(node_id)
        return self._to_result(node) if node else None

    def resolve(self, name: str) -> CityPlaceResult | None:
        node = self.graph.resolve_local_name(name)
        return self._to_result(node) if node else None

    def neighbors(self, node_id: str, relation: str | None = None) -> list[CityPlaceResult]:
        return [self._to_result(node) for node in self.graph.neighbors(node_id, relation)]

    def snapshot(self) -> dict[str, Any]:
        return {
            **self.graph.stats(),
            "city": self.city,
            "knowledge_mode": "PHASE0_SEED",
            "source_policy": "local_graph_only",
            "retrieved_at": datetime.now(UTC).isoformat(),
        }


__all__ = ["CityKnowledgeService", "CityPlaceResult"]
