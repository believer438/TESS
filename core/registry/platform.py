"""Bootstrap des dépendances de plateforme utilisées par le Core TESS."""

from __future__ import annotations

from dataclasses import dataclass

from core.registry.tool_registry import (
    InMemoryToolRegistry,
    register_all_agent_tools,
)


@dataclass(frozen=True, slots=True)
class PlatformBootstrap:
    """Ressources partagées par les agents, sans accès direct aux connecteurs."""

    tool_registry: InMemoryToolRegistry
    registered_tools: int

    @property
    def connector_tool_count(self) -> int:
        return len(self.tool_registry.list_connector_tools())


def bootstrap_platform(
    *,
    tool_registry: InMemoryToolRegistry | None = None,
    include_domain_tools: bool = True,
) -> PlatformBootstrap:
    """Initialise le registre de tools de façon idempotente."""

    registry = tool_registry or InMemoryToolRegistry()
    registered_tools = register_all_agent_tools(
        registry,
        include_domain_tools=include_domain_tools,
    )
    return PlatformBootstrap(
        tool_registry=registry,
        registered_tools=registered_tools,
    )


__all__ = ["PlatformBootstrap", "bootstrap_platform"]
