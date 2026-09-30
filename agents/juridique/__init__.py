"""Agents domaine Juridique."""

from .legal_agent import legal_agent
from .complaint_agent import complaint_agent
from .case_management_agent import case_management_agent
from .orchestrator import juridique_orchestrator

JURIDIQUE_AGENTS = [
    legal_agent,
    complaint_agent,
    case_management_agent,
    juridique_orchestrator,
]

__all__ = [
    "JURIDIQUE_AGENTS",
    "legal_agent",
    "complaint_agent",
    "case_management_agent",
    "juridique_orchestrator",
]
