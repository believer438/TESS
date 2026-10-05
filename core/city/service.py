"""Service applicatif de connaissance locale — Goma.

Les agents passent par cette façade : ils ne lisent aucune intégration externe.
Chaque résultat expose sa confiance, ses sources et son statut de fraîcheur.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from core.knowledge.local_graph import GraphEdge, GomaLocalGraph, GraphNode, NodeType, get_local_graph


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
        self._knowledge_mode = "PHASE0_SEED"
        self._source_policy = "local_graph_only"

    async def hydrate_from_database(self, database: Any) -> int:
        """Charge le modèle geo persistant sans fabriquer de repli silencieux.

        Le backend garde ensuite un cache mémoire en lecture rapide. Si
        Supabase ne contient aucun lieu, le résultat reste vide et le snapshot
        le montre explicitement ; le graphe seedé est réservé au mode dégradé
        et aux tests.
        """
        from sqlalchemy import text

        nodes: list[GraphNode] = []
        async with database.session() as session:
            places = (
                await session.execute(
                    text(
                        """SELECT id::text, name, place_type, latitude, longitude,
                        city, metadata FROM geo.places ORDER BY name"""
                    )
                )
            ).mappings().all()
            landmarks = (
                await session.execute(
                    text(
                        """SELECT id::text, name, category, latitude, longitude,
                        metadata FROM geo.landmarks ORDER BY name"""
                    )
                )
            ).mappings().all()
            relations = (
                await session.execute(
                    text(
                        """SELECT source_place_id::text, target_place_id::text,
                        relation, metadata FROM geo.place_relations"""
                    )
                )
            ).mappings().all()

        def attributes(raw: Any) -> dict[str, Any]:
            return dict(raw) if isinstance(raw, dict) else {}

        for row in places:
            metadata = attributes(row["metadata"])
            nodes.append(
                GraphNode(
                    node_id=str(row["id"]),
                    node_type=NodeType.PLACE,
                    name=str(row["name"]),
                    local_names=list(metadata.get("local_names", [])),
                    lat=float(row["latitude"]) if row["latitude"] is not None else None,
                    lon=float(row["longitude"]) if row["longitude"] is not None else None,
                    attributes={"place_type": row["place_type"], "city": row["city"], **metadata},
                    sources=list(metadata.get("sources", ["supabase:geo.places"])),
                    confidence=float(metadata.get("confidence", 0.5)),
                )
            )
        for row in landmarks:
            metadata = attributes(row["metadata"])
            nodes.append(
                GraphNode(
                    node_id=str(row["id"]),
                    node_type=NodeType.LANDMARK,
                    name=str(row["name"]),
                    local_names=list(metadata.get("local_names", [])),
                    lat=float(row["latitude"]) if row["latitude"] is not None else None,
                    lon=float(row["longitude"]) if row["longitude"] is not None else None,
                    attributes={"category": row["category"], **metadata},
                    sources=list(metadata.get("sources", ["supabase:geo.landmarks"])),
                    confidence=float(metadata.get("confidence", 0.5)),
                )
            )

        self.graph = GomaLocalGraph(seed=False)
        self._knowledge_mode = "SUPABASE_GEO"
        self._source_policy = "supabase_geo_only"
        for node in nodes:
            self.graph.add_node(node)
        known = {node.node_id for node in nodes}
        for index, row in enumerate(relations):
            source = str(row["source_place_id"])
            target = str(row["target_place_id"])
            if source in known and target in known:
                self.graph.add_edge(
                    GraphEdge(
                        f"db_relation_{index}",
                        source,
                        target,
                        str(row["relation"]),
                        attributes(row["metadata"]),
                    )
                )
        return len(nodes)

    def _to_result(self, node: GraphNode) -> CityPlaceResult:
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
            freshness=str(node.attributes.get("freshness", self._knowledge_mode)),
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
            "knowledge_mode": self._knowledge_mode,
            "source_policy": self._source_policy,
            "retrieved_at": datetime.now(UTC).isoformat(),
        }


__all__ = ["CityKnowledgeService", "CityPlaceResult"]
