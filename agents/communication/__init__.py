"""Agents domaine Communication."""

from .call_agent import call_agent
from .messaging_agent import messaging_agent
from .translation_agent import translation_agent
from .notification_agent import notification_agent
from .reminder_agent import reminder_agent
from .follow_up_agent import follow_up_agent
from .orchestrator import communication_orchestrator

COMMUNICATION_AGENTS = [
    call_agent,
    messaging_agent,
    translation_agent,
    notification_agent,
    reminder_agent,
    follow_up_agent,
    communication_orchestrator,
]

__all__ = [
    "COMMUNICATION_AGENTS",
    "call_agent",
    "messaging_agent",
    "translation_agent",
    "notification_agent",
    "reminder_agent",
    "follow_up_agent",
    "communication_orchestrator",
]
