"""Résolution bornée d'un outil explicitement sélectionné.

Cette couche ne comprend pas le langage naturel. Le cerveau fournit un
identifiant de tool ; le registre vérifie ensuite l'appartenance à l'agent et
les permissions. Une absence d'identifiant ne déclenche aucun outil.
"""

from __future__ import annotations

from dataclasses import dataclass

from core.registry.tool_registry import InMemoryToolRegistry
from core.types.common import ToolDefinition


@dataclass(frozen=True)
class ToolCandidate:
    tool: ToolDefinition
    score: int
    matched_keywords: tuple[str, ...] = ()


class ToolDiscovery:
    """Retourne uniquement un outil explicitement demandé et autorisé."""

    def __init__(self, registry: InMemoryToolRegistry) -> None:
        self.registry = registry

    def discover(
        self,
        agent_id: str,
        text: str | None,
        permissions: list[str] | None = None,
        *,
        limit: int = 3,
        tool_id: str | None = None,
    ) -> list[ToolCandidate]:
        requested_id = str(tool_id or text or "").strip()
        if not requested_id:
            return []
        granted = set(permissions or [])
        candidates: list[ToolCandidate] = []
        for tool in self.registry.list_for_agent(agent_id):
            if tool.tool_id != requested_id:
                continue
            if granted and "*" not in granted and not any(
                permission in granted
                or f"{permission.split(':')[0]}:*" in granted
                or "admin:*" in granted
                for permission in tool.permissions
            ):
                continue
            candidates.append(ToolCandidate(tool, 1, ()))
        return candidates[:limit]

    def select_one(
        self, agent_id: str, text: str, permissions: list[str] | None = None
    ) -> ToolCandidate | None:
        candidates = self.discover(agent_id, text, permissions, limit=1)
        return candidates[0] if candidates else None
