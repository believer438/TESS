"""Agents domaine Tourism — tourisme local et points d'intérêt."""

from .tourism_agent import tourism_agent

TOURISM_AGENTS = [tourism_agent]

__all__ = ["TOURISM_AGENTS", "tourism_agent"]
