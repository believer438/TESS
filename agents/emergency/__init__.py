"""Domaine urgence — agents et workflows."""

from agents.emergency.communication_agent import CommunicationAgent
from agents.emergency.crisis_communication_agent import CrisisCommunicationAgent
from agents.emergency.emergency_agent import EmergencyAgent
from agents.emergency.fire_agent import FireAgent
from agents.emergency.location_agent import LocationAgent
from agents.emergency.medical_agent import MedicalAgent

__all__ = [
    "EmergencyAgent",
    "FireAgent",
    "MedicalAgent",
    "LocationAgent",
    "CommunicationAgent",
    "CrisisCommunicationAgent",
    "create_emergency_agents",
]


def create_emergency_agents(event_bus=None, registry=None):
    emergency = EmergencyAgent(event_bus=event_bus, registry=registry)
    return [
        emergency,
        FireAgent(event_bus),
        MedicalAgent(event_bus),
        LocationAgent(event_bus),
        CommunicationAgent(event_bus),
        CrisisCommunicationAgent(event_bus),
    ]
