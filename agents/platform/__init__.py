"""Agents de plateforme et méta-outillage TESS."""

from agents.platform.detail_agent import DetailAgent, detail_agent

PLATFORM_AGENTS = [detail_agent]

__all__ = ["DetailAgent", "PLATFORM_AGENTS", "detail_agent"]