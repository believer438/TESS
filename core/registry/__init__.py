"""Registres plug-and-play TESS — agents, tools, skills."""

from core.registry.agent_registry import AgentDefinition, AgentPlugin, AgentRegistry
from core.registry.platform import PlatformBootstrap, bootstrap_platform
from core.registry.tool_registry import (
    ConnectorToolBinding,
    InMemoryToolRegistry,
    get_tool_registry,
    register_all_agent_tools,
    register_connector_tools,
    validate_connector_tool_coverage,
)

__all__ = [
    "AgentDefinition",
    "AgentPlugin",
    "AgentRegistry",
    "ConnectorToolBinding",
    "InMemoryToolRegistry",
    "PlatformBootstrap",
    "bootstrap_platform",
    "get_tool_registry",
    "register_all_agent_tools",
    "register_connector_tools",
    "validate_connector_tool_coverage",
]
