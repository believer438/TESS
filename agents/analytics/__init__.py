"""Agents domaine Analytics — métriques et tableaux de bord."""

from .analytics_agent import analytics_agent

ANALYTICS_AGENTS = [analytics_agent]

__all__ = ["ANALYTICS_AGENTS", "analytics_agent"]
