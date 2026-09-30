"""Mémoire géographique (stub) — connaissance locale et alias de lieux."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from core.memory.base import InMemoryDomainStore, MemoryDomain

if TYPE_CHECKING:
    from core.knowledge.local_graph import GomaLocalGraph


class GeoMemoryStub(InMemoryDomainStore):
    """
    Stub pour la connaissance géographique locale (Goma, quartiers, repères).
    Séparée de User Memory (lieux privés) et Institutional City Memory.
    """

    def __init__(self) -> None:
        super().__init__(MemoryDomain.GEO)

    def set_place(self, place_id: str, data: dict[str, Any]) -> None:
        self.set("places", place_id, data)

    def get_place(self, place_id: str) -> dict[str, Any] | None:
        places: dict[str, Any] = self.get("places", place_id) or {}
        return places if places else None

    def add_alias(self, alias: str, place_id: str) -> None:
        aliases: dict[str, str] = self.get("global", "aliases") or {}
        aliases[alias.lower()] = place_id
        self.set("global", "aliases", aliases)

    def resolve_alias(self, alias: str) -> str | None:
        aliases: dict[str, str] = self.get("global", "aliases") or {}
        return aliases.get(alias.lower())

    def hydrate_from_local_graph(self, graph: GomaLocalGraph | None = None) -> int:
        """Alimente GeoMemory depuis le graphe de connaissance locale Goma."""
        from core.knowledge.local_graph import get_local_graph

        local_graph = graph or get_local_graph()
        count = 0

        for node in local_graph.search(""):
            payload = node.to_dict()
            self.set_place(node.node_id, payload)
            self.add_alias(node.name, node.node_id)
            for local_name in node.local_names:
                self.add_alias(local_name, node.node_id)
            count += 1

        self.set("global", "city", local_graph.stats())
        return count

    def lookup(self, query: str) -> dict[str, Any] | None:
        """Résout un alias ou nom vers les données lieu enregistrées."""
        place_id = self.resolve_alias(query)
        if place_id:
            return self.get_place(place_id)

        q = query.lower()
        for pid in self.list_keys("places"):
            place = self.get_place(pid)
            if not place:
                continue
            names = [str(place.get("name", "")).lower()]
            names.extend(str(n).lower() for n in place.get("local_names", []))
            if any(q in name or name in q for name in names if name):
                return place
        return None
