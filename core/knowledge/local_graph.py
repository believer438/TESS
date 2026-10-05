"""TESS Local Knowledge Graph — stub Goma.

Représentation locale des lieux, noms populaires, repères et relations.
TESS orchestre et enrichit ; il ne remplace pas les cartes externes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class NodeType(str, Enum):
    PLACE = "place"
    QUARTER = "quarter"
    LANDMARK = "landmark"
    ROUTE = "route"
    INSTITUTION = "institution"
    BUSINESS = "business"
    EVENT = "event"


@dataclass
class GraphNode:
    """Nœud du graphe de connaissance locale."""

    node_id: str
    node_type: NodeType
    name: str
    local_names: list[str] = field(default_factory=list)
    lat: float | None = None
    lon: float | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    sources: list[str] = field(default_factory=list)
    confidence: float = 0.5

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "node_type": self.node_type.value,
            "name": self.name,
            "local_names": self.local_names,
            "lat": self.lat,
            "lon": self.lon,
            "attributes": self.attributes,
            "sources": self.sources,
            "confidence": self.confidence,
        }


@dataclass
class GraphEdge:
    """Relation entre nœuds."""

    edge_id: str
    source_id: str
    target_id: str
    relation: str
    attributes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "edge_id": self.edge_id,
            "source_id": self.source_id,
            "target_id": self.target_id,
            "relation": self.relation,
            "attributes": self.attributes,
        }


def _seed_goma_graph() -> tuple[list[GraphNode], list[GraphEdge]]:
    """Données initiales stub — quartiers et repères Goma."""
    nodes = [
        GraphNode(
            node_id="goma_city",
            node_type=NodeType.PLACE,
            name="Goma",
            local_names=["Goma centre"],
            lat=-1.678,
            lon=29.221,
            attributes={"country": "RD Congo", "province": "Nord-Kivu"},
            sources=["tess_seed"],
            confidence=0.95,
        ),
        GraphNode(
            node_id="quarter_himbi",
            node_type=NodeType.QUARTER,
            name="Himbi",
            local_names=["Quartier Himbi"],
            lat=-1.685,
            lon=29.210,
            sources=["tess_seed", "openstreetmap_stub"],
            confidence=0.8,
        ),
        GraphNode(
            node_id="quarter_katindo",
            node_type=NodeType.QUARTER,
            name="Katindo",
            local_names=["Katindo centre"],
            lat=-1.672,
            lon=29.228,
            sources=["tess_seed"],
            confidence=0.8,
        ),
        GraphNode(
            node_id="landmark_volcano",
            node_type=NodeType.LANDMARK,
            name="Nyiragongo",
            local_names=["Volcan Nyiragongo"],
            lat=-1.52,
            lon=29.25,
            attributes={"type": "volcano"},
            sources=["tess_seed"],
            confidence=0.9,
        ),
        GraphNode(
            node_id="inst_hop_gen",
            node_type=NodeType.INSTITUTION,
            name="Hôpital Général de Goma",
            local_names=["Hopital General"],
            lat=-1.679,
            lon=29.225,
            attributes={"category": "hospital", "emergency": True},
            sources=["tess_seed", "hospital_connector_mock"],
            confidence=0.75,
        ),
        GraphNode(
            node_id="biz_market_001",
            node_type=NodeType.BUSINESS,
            name="Marché central Goma",
            local_names=["Grand marché", "Marché central"],
            lat=-1.677,
            lon=29.223,
            attributes={"category": "market"},
            sources=["tess_seed"],
            confidence=0.7,
        ),
    ]
    edges = [
        GraphEdge("e1", "quarter_himbi", "goma_city", "part_of"),
        GraphEdge("e2", "quarter_katindo", "goma_city", "part_of"),
        GraphEdge("e3", "inst_hop_gen", "quarter_katindo", "located_in"),
        GraphEdge("e4", "biz_market_001", "goma_city", "located_in"),
        GraphEdge("e5", "landmark_volcano", "goma_city", "near"),
    ]
    return nodes, edges


class GomaLocalGraph:
    """Graphe de connaissance locale — Goma (stub Phase 0)."""

    def __init__(self, *, seed: bool = True) -> None:
        nodes, edges = _seed_goma_graph() if seed else ([], [])
        self._nodes: dict[str, GraphNode] = {n.node_id: n for n in nodes}
        self._edges: list[GraphEdge] = edges

    def get_node(self, node_id: str) -> GraphNode | None:
        return self._nodes.get(node_id)

    def search(
        self,
        query: str,
        *,
        node_type: NodeType | None = None,
        min_confidence: float = 0.0,
    ) -> list[GraphNode]:
        """Recherche par nom officiel ou nom local."""
        q = query.lower().strip()
        results: list[GraphNode] = []
        for node in self._nodes.values():
            if node_type and node.node_type != node_type:
                continue
            if node.confidence < min_confidence:
                continue
            names = [node.name.lower(), *[n.lower() for n in node.local_names]]
            if not q or any(q in name for name in names):
                results.append(node)
        return sorted(results, key=lambda n: n.confidence, reverse=True)

    def resolve_local_name(self, local_name: str) -> GraphNode | None:
        """Résout un nom populaire vers un nœud canonique."""
        matches = self.search(local_name)
        return matches[0] if matches else None

    def neighbors(self, node_id: str, relation: str | None = None) -> list[GraphNode]:
        """Nœuds voisins via les arêtes."""
        neighbor_ids: list[str] = []
        for edge in self._edges:
            if edge.source_id == node_id and (relation is None or edge.relation == relation):
                neighbor_ids.append(edge.target_id)
            elif edge.target_id == node_id and (relation is None or edge.relation == relation):
                neighbor_ids.append(edge.source_id)
        return [self._nodes[nid] for nid in neighbor_ids if nid in self._nodes]

    def add_node(self, node: GraphNode) -> None:
        self._nodes[node.node_id] = node

    def add_edge(self, edge: GraphEdge) -> None:
        self._edges.append(edge)

    def stats(self) -> dict[str, Any]:
        by_type: dict[str, int] = {}
        for node in self._nodes.values():
            key = node.node_type.value
            by_type[key] = by_type.get(key, 0) + 1
        return {
            "city": "Goma",
            "node_count": len(self._nodes),
            "edge_count": len(self._edges),
            "by_type": by_type,
        }

    def export_subgraph(self, root_id: str, depth: int = 1) -> dict[str, Any]:
        """Exporte un sous-graphe pour l'orchestrateur."""
        visited: set[str] = set()
        frontier = [root_id]

        for _ in range(depth + 1):
            next_frontier: list[str] = []
            for nid in frontier:
                if nid in visited or nid not in self._nodes:
                    continue
                visited.add(nid)
                for edge in self._edges:
                    if edge.source_id == nid:
                        next_frontier.append(edge.target_id)
                    elif edge.target_id == nid:
                        next_frontier.append(edge.source_id)
            frontier = next_frontier

        nodes = [self._nodes[nid].to_dict() for nid in visited if nid in self._nodes]
        edges = [
            e.to_dict()
            for e in self._edges
            if e.source_id in visited and e.target_id in visited
        ]
        return {"root_id": root_id, "nodes": nodes, "edges": edges}


_LOCAL_GRAPH: GomaLocalGraph | None = None


def get_local_graph() -> GomaLocalGraph:
    global _LOCAL_GRAPH
    if _LOCAL_GRAPH is None:
        _LOCAL_GRAPH = GomaLocalGraph()
    return _LOCAL_GRAPH
