"""Agents stub pour tests et démonstration de l'orchestrateur."""

from __future__ import annotations

from typing import Any

from core.registry.agent_registry import AgentDefinition, AgentPlugin, AgentRegistry
from core.types.common import AgentHandleInput, AgentHandleResult, AgentStatus, RiskLevel


class StubAgent(AgentPlugin):
    """Agent générique stub — accepte toute tâche."""

    def __init__(
        self,
        agent_id: str,
        name: str,
        *,
        domain: str = "general",
        capabilities: list[str] | None = None,
        keywords: list[str] | None = None,
        risk_level: RiskLevel = RiskLevel.LOW,
    ) -> None:
        self._definition = AgentDefinition(
            agent_id=agent_id,
            name=name,
            capabilities=capabilities or ["process"],
            supported_domains=[domain],
            keywords=keywords or [],
            risk_level=risk_level,
            status=AgentStatus.ONLINE,
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input_data: AgentHandleInput) -> AgentHandleResult:
        return AgentHandleResult(
            agent_id=self._definition.agent_id,
            status="COMPLETED",
            message=f"Stub {self._definition.name} a traité la tâche",
            output={
                "capability": input_data.context.get("capability", "process"),
                "mock": True,
            },
        )

    async def health(self) -> dict[str, Any]:
        return {
            "status": "degraded",
            "agent_id": self._definition.agent_id,
            "implemented": False,
            "details": "Agent de démonstration non exécutable en production",
        }


def register_demo_agents(registry: AgentRegistry) -> None:
    """Enregistre les agents stub pour démonstration."""
    agents = [
        StubAgent(
            "emergency-agent",
            "Emergency Agent",
            domain="emergency",
            capabilities=["emergency_response", "classify_emergency"],
            keywords=["incendie", "fire", "urgence", "emergency", "accident"],
            risk_level=RiskLevel.CRITICAL,
        ),
        StubAgent(
            "location-agent",
            "Location Agent",
            domain="geo",
            capabilities=["resolve_location", "geolocation"],
            keywords=["localisation", "location", "adresse", "où"],
        ),
        StubAgent(
            "communication-agent",
            "Communication Agent",
            domain="communication",
            capabilities=["contact_service", "send_alert"],
            keywords=["appeler", "call", "contacter"],
        ),
        StubAgent(
            "medical-agent",
            "Medical Agent",
            domain="medical",
            capabilities=["assess_medical", "find_hospital"],
            keywords=["hôpital", "hopital", "medical", "blessé", "blesse"],
            risk_level=RiskLevel.HIGH,
        ),
        StubAgent(
            "legal-triage-agent",
            "Legal Triage Agent",
            domain="legal",
            capabilities=["legal_triage"],
            keywords=["avocat", "legal", "juridique", "employeur", "abus"],
            risk_level=RiskLevel.HIGH,
        ),
        StubAgent(
            "navigation-agent",
            "Navigation Agent",
            domain="navigation",
            capabilities=["resolve_destination", "compute_route"],
            keywords=["navigation", "route", "emmène", "emmeme"],
        ),
        StubAgent(
            "traffic-agent",
            "Traffic Agent",
            domain="traffic",
            capabilities=["check_traffic"],
            keywords=["trafic", "traffic", "embouteillage"],
        ),
        StubAgent(
            "commerce-agent",
            "Commerce Agent",
            domain="commerce",
            capabilities=["search_products"],
            keywords=["acheter", "produit", "chaussure", "panier"],
        ),
        StubAgent(
            "supervisor-agent",
            "Supervisor Agent",
            domain="general",
            capabilities=["process_intent", "supervise"],
            keywords=[],
        ),
    ]

    for agent in agents:
        if registry.get(agent.definition.agent_id) is None:
            registry.register(agent)
