"""Agents domaine Edge — exécution locale et mode dégradé."""

from .edge_agent import edge_agent

EDGE_AGENTS = [edge_agent]

__all__ = ["EDGE_AGENTS", "edge_agent"]
