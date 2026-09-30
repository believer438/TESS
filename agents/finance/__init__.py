"""Agents domaine Finance."""

from .banking_agent import banking_agent
from .payment_agent import payment_agent
from .fraud_detection_agent import fraud_detection_agent
from .orchestrator import finance_orchestrator

FINANCE_AGENTS = [
    banking_agent,
    payment_agent,
    fraud_detection_agent,
    finance_orchestrator,
]

__all__ = [
    "FINANCE_AGENTS",
    "banking_agent",
    "payment_agent",
    "fraud_detection_agent",
    "finance_orchestrator",
]
