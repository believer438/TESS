"""
Bootstrap agents TESS — Core, Urgence et domaines.

Usage (depuis T.E.S.S/) :
    PYTHONPATH=. python -c "from agents.bootstrap import bootstrap_all_agents; ..."
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agents.base.registry import InMemoryAgentRegistry
from agents.core import create_core_agents
from agents.emergency import create_emergency_agents
from core.events.bus import AsyncEventBus
from core.registry.platform import bootstrap_platform
from core.registry.tool_registry import InMemoryToolRegistry
from core.types.common import RiskLevel, ToolDefinition

CORE_EMERGENCY_TOOLS: list[ToolDefinition] = [
    ToolDefinition(
        tool_id="alert_services",
        name="Alert Services",
        description="Alerte les services d'urgence autorisés",
        agent_ids=["emergency-agent", "fire-agent"],
        permissions=["emergency:alert"],
        risk_level=RiskLevel.CRITICAL,
        confirmation_required=True,
        input_schema={"type": "object", "properties": {"location": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"reference": {"type": "string"}}},
    ),
    ToolDefinition(
        tool_id="analyze",
        name="Analyze",
        description="Analyse sémantique et inférence",
        agent_ids=["reasoning-agent"],
        permissions=["core:reason"],
        risk_level=RiskLevel.LOW,
        input_schema={"type": "object", "properties": {"text": {"type": "string"}}},
        output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="create_plan",
        name="Create Plan",
        description="Création d'un plan d'actions",
        agent_ids=["planning-agent"],
        permissions=["core:plan"],
        risk_level=RiskLevel.LOW,
        input_schema={"type": "object"},
        output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="get_user_location",
        name="Get User Location",
        description="Résout la localisation utilisateur avec consentement",
        agent_ids=["location-agent"],
        permissions=["location:read"],
        risk_level=RiskLevel.LOW,
        input_schema={"type": "object"},
        output_schema={"type": "object", "properties": {"location": {"type": "string"}}},
    ),
    ToolDefinition(
        tool_id="contact_fire_department",
        name="Contact Fire Department",
        description="Prépare une alerte pompiers",
        agent_ids=["fire-agent"],
        permissions=["emergency:fire"],
        risk_level=RiskLevel.CRITICAL,
        confirmation_required=True,
        input_schema={"type": "object", "properties": {"location": {"type": "string"}}},
        output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="triage",
        name="Medical Triage",
        description="Triage médical textuel",
        agent_ids=["medical-agent"],
        permissions=["medical:*"],
        risk_level=RiskLevel.CRITICAL,
        input_schema={"type": "object"},
        output_schema={"type": "object", "properties": {"severity": {"type": "string"}}},
    ),
    ToolDefinition(
        tool_id="request_ambulance",
        name="Request Ambulance",
        description="Prépare une demande d'ambulance",
        agent_ids=["medical-agent"],
        permissions=["medical:*"],
        risk_level=RiskLevel.CRITICAL,
        confirmation_required=True,
        input_schema={"type": "object"},
        output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="push_notification",
        name="Push Notification",
        description="Prépare une notification push",
        agent_ids=["communication-agent"],
        permissions=["communication:send"],
        risk_level=RiskLevel.HIGH,
        input_schema={"type": "object"},
        output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="log_action",
        name="Log Action",
        description="Journalise une action pour audit",
        agent_ids=["audit-agent"],
        permissions=["core:audit"],
        risk_level=RiskLevel.LOW,
        input_schema={"type": "object"},
        output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="assess_risk",
        name="Assess Risk",
        description="Évalue le niveau de risque d'une action",
        agent_ids=["security-agent"],
        permissions=["core:security"],
        risk_level=RiskLevel.MEDIUM,
        input_schema={"type": "object"},
        output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="verify_identity",
        name="Verify Identity",
        description="Vérifie le rattachement de l'acteur à son tenant et sa mission",
        agent_ids=["security-agent"],
        permissions=["core:security"],
        risk_level=RiskLevel.MEDIUM,
        input_schema={"type": "object"},
        output_schema={"type": "object", "properties": {"verified": {"type": "boolean"}}},
    ),
    ToolDefinition(
        tool_id="check_permissions",
        name="Check Permissions",
        description="Vérifie la moindre permission requise pour une action ou tool",
        agent_ids=["security-agent"],
        permissions=["core:security"],
        risk_level=RiskLevel.MEDIUM,
        input_schema={"type": "object"},
        output_schema={"type": "object", "properties": {"allowed": {"type": "boolean"}}},
    ),
    ToolDefinition(
        tool_id="broadcast_alert",
        name="Broadcast Alert",
        description="Prépare une diffusion d'alerte de crise",
        agent_ids=["crisis-communication-agent"],
        permissions=["emergency:crisis_comms"],
        risk_level=RiskLevel.CRITICAL,
        confirmation_required=True,
        input_schema={"type": "object"},
        output_schema={"type": "object"},
    ),
]


@dataclass
class CoreEmergencyBootstrap:
    agent_registry: InMemoryAgentRegistry
    tool_registry: InMemoryToolRegistry
    event_bus: AsyncEventBus

    def __post_init__(self) -> None:
        self.tool_registry.set_event_bus(self.event_bus)

    @classmethod
    def create(cls) -> CoreEmergencyBootstrap:
        boot = cls(
            agent_registry=InMemoryAgentRegistry(),
            tool_registry=InMemoryToolRegistry(),
            event_bus=AsyncEventBus(),
        )
        return boot


def bootstrap_core_emergency(
    bootstrap: CoreEmergencyBootstrap | None = None,
) -> CoreEmergencyBootstrap:
    """Enregistre agents Core + Urgence et tools associés."""
    boot = bootstrap or CoreEmergencyBootstrap.create()

    for agent in create_core_agents(boot.event_bus):
        if boot.agent_registry.get(agent.definition.id) is None:
            boot.agent_registry.register(agent)

    for agent in create_emergency_agents(boot.event_bus, boot.agent_registry):
        if boot.agent_registry.get(agent.definition.id) is None:
            boot.agent_registry.register(agent)

    for tool in CORE_EMERGENCY_TOOLS:
        if boot.tool_registry.get(tool.tool_id) is None:
            boot.tool_registry.register(tool)

    bootstrap_platform(tool_registry=boot.tool_registry)

    return boot


def bootstrap_all_agents(
    bootstrap: CoreEmergencyBootstrap | None = None,
) -> CoreEmergencyBootstrap:
    """
    Bootstrap legacy de compatibilité : Core + Urgence + anciens domaines.

    Le runtime de production utilise ``bootstrap_canonical_agents`` et ne doit
    pas appeler ce chemin historique.

    Le registre InMemoryAgentRegistry retourné est partagé avec WorkflowEngine et l'orchestrateur.
    """
    from agents.index import register_all_agents

    boot = bootstrap_core_emergency(bootstrap)
    register_all_agents(boot.agent_registry)

    return boot


def bootstrap_canonical_agents(
    bootstrap: CoreEmergencyBootstrap | None = None,
) -> CoreEmergencyBootstrap:
    """Bootstrap de production: exactement quatre agents métier.

    Les agents historiques ne sont pas supprimés physiquement afin de garder
    les imports et les migrations compatibles, mais ils ne sont plus une
    capacité active du runtime principal.
    """
    from agents.canonical import CANONICAL_AGENTS

    boot = bootstrap or CoreEmergencyBootstrap.create()
    for agent in CANONICAL_AGENTS:
        if boot.agent_registry.get(agent.definition.id) is None:
            boot.agent_registry.register(agent)
    return boot


def agent_count(bootstrap: CoreEmergencyBootstrap) -> int:
    return len(bootstrap.agent_registry.list_definitions())


def list_core_emergency_agents(bootstrap: CoreEmergencyBootstrap) -> list[dict[str, Any]]:
    return [
        {
            "id": d.id,
            "name": d.name,
            "domain": d.domain,
            "permissions": d.permissions,
            "tools": d.tools,
            "scope": d.scope,
            "can": d.can,
            "cannot": d.cannot,
            "has_mini_orchestrator": d.has_mini_orchestrator,
            "risk_level": d.risk_level,
        }
        for d in bootstrap.agent_registry.list_definitions()
    ]


__all__ = [
    "CORE_EMERGENCY_TOOLS",
    "CoreEmergencyBootstrap",
    "agent_count",
    "bootstrap_all_agents",
    "bootstrap_canonical_agents",
    "bootstrap_core_emergency",
    "list_core_emergency_agents",
]
