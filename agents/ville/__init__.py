"""Agents domaine Ville — trafic, mobilité, cartographie, connaissance locale."""

from .traffic_agent import traffic_agent
from .mobility_agent import mobility_agent
from .mapping_agent import mapping_agent
from .local_knowledge_agent import local_knowledge_agent
from .infrastructure_agent import infrastructure_agent
from .weather_agent import weather_agent
from .orchestrator import ville_orchestrator

VILLE_AGENTS = [
    traffic_agent,
    mobility_agent,
    mapping_agent,
    local_knowledge_agent,
    infrastructure_agent,
    weather_agent,
    ville_orchestrator,
]

__all__ = [
    "VILLE_AGENTS",
    "traffic_agent",
    "mobility_agent",
    "mapping_agent",
    "local_knowledge_agent",
    "infrastructure_agent",
    "weather_agent",
    "ville_orchestrator",
]
