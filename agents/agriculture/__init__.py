"""Agents domaine Agriculture — conseils agricoles et météo locale."""

from .agriculture_agent import agriculture_agent

AGRICULTURE_AGENTS = [agriculture_agent]

__all__ = ["AGRICULTURE_AGENTS", "agriculture_agent"]
