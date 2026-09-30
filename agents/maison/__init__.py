"""Agents domaine Maison / domotique."""

from .home_agent import home_agent
from .iot_agent import iot_agent
from .device_agent import device_agent
from .orchestrator import maison_orchestrator

MAISON_AGENTS = [home_agent, iot_agent, device_agent, maison_orchestrator]

__all__ = [
    "MAISON_AGENTS",
    "home_agent",
    "iot_agent",
    "device_agent",
    "maison_orchestrator",
]
