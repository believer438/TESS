"""Agents domaine Live — vidéo temps réel et détection d'événements."""

from .tess_live_agent import tess_live_agent

LIVE_AGENTS = [tess_live_agent]

__all__ = ["LIVE_AGENTS", "tess_live_agent"]
