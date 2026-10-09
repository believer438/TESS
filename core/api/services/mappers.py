"""Conversions entre modèles Core et schémas API Gateway."""

from __future__ import annotations

from datetime import UTC, datetime

from core.api.schemas import (
    AgentDefinitionSchema,
    AgentStatus as ApiAgentStatus,
    ConnectedAccountSchema,
    MarketplaceItemSchema,
    MissionPriority as ApiMissionPriority,
    MissionSchema,
    MissionStatus as ApiMissionStatus,
    MissionTaskSchema,
    RiskLevel as ApiRiskLevel,
    ToolDefinitionSchema,
)
from core.integrations.connect import ConnectedService, ServiceConnectionStatus
from core.mission.models import Mission, MissionTask
from core.registry.agent_registry import AgentDefinition
from core.skills.registry import SkillManifest, SkillStatus
from core.types.common import (
    AgentStatus as CoreAgentStatus,
    MissionPriority as CoreMissionPriority,
    MissionStatus as CoreMissionStatus,
    RiskLevel as CoreRiskLevel,
    ToolDefinition,
)

_API_TO_CORE_STATUS: dict[ApiMissionStatus, CoreMissionStatus] = {
    ApiMissionStatus.CREATED: CoreMissionStatus.CREATED,
    ApiMissionStatus.PLANNING: CoreMissionStatus.PLANNED,
    ApiMissionStatus.RUNNING: CoreMissionStatus.RUNNING,
    ApiMissionStatus.WAITING_APPROVAL: CoreMissionStatus.WAITING_APPROVAL,
    ApiMissionStatus.WAITING_EXTERNAL: CoreMissionStatus.WAITING_EXTERNAL_SERVICE,
    ApiMissionStatus.COMPLETED: CoreMissionStatus.COMPLETED,
    ApiMissionStatus.FAILED: CoreMissionStatus.FAILED,
    ApiMissionStatus.CANCELLED: CoreMissionStatus.CANCELLED,
}

_CORE_TO_API_STATUS: dict[CoreMissionStatus, ApiMissionStatus] = {
    CoreMissionStatus.CREATED: ApiMissionStatus.CREATED,
    CoreMissionStatus.CLASSIFIED: ApiMissionStatus.PLANNING,
    CoreMissionStatus.PLANNED: ApiMissionStatus.PLANNING,
    CoreMissionStatus.WAITING_APPROVAL: ApiMissionStatus.WAITING_APPROVAL,
    CoreMissionStatus.AUTHORIZED: ApiMissionStatus.PLANNING,
    CoreMissionStatus.RUNNING: ApiMissionStatus.RUNNING,
    CoreMissionStatus.WAITING_EXTERNAL_SERVICE: ApiMissionStatus.WAITING_EXTERNAL,
    CoreMissionStatus.WAITING_HUMAN: ApiMissionStatus.WAITING_APPROVAL,
    CoreMissionStatus.COMPLETED: ApiMissionStatus.COMPLETED,
    CoreMissionStatus.FAILED: ApiMissionStatus.FAILED,
    CoreMissionStatus.CANCELLED: ApiMissionStatus.CANCELLED,
    CoreMissionStatus.EXPIRED: ApiMissionStatus.FAILED,
}


def api_status_to_core(status: ApiMissionStatus) -> CoreMissionStatus:
    return _API_TO_CORE_STATUS.get(status, CoreMissionStatus.CREATED)


def core_status_to_api(status: CoreMissionStatus) -> ApiMissionStatus:
    return _CORE_TO_API_STATUS.get(status, ApiMissionStatus.CREATED)


def core_priority_to_api(priority: CoreMissionPriority) -> ApiMissionPriority:
    return ApiMissionPriority(priority.value)


def api_priority_to_core(priority: ApiMissionPriority) -> CoreMissionPriority:
    return CoreMissionPriority(priority.value)


def core_risk_to_api(risk: CoreRiskLevel) -> ApiRiskLevel:
    return ApiRiskLevel(risk.value)


def mission_task_to_schema(task: MissionTask) -> MissionTaskSchema:
    return MissionTaskSchema(
        task_id=task.task_id,
        agent_id=task.assigned_agent,
        tool_id=task.capability or None,
        status=task.status.value,
        input=task.input or None,
        output=task.result,
    )


def mission_to_schema(mission: Mission) -> MissionSchema:
    created = datetime.fromisoformat(mission.created_at.replace("Z", "+00:00"))
    updated = datetime.fromisoformat(mission.updated_at.replace("Z", "+00:00"))
    return MissionSchema(
        mission_id=mission.mission_id,
        title=mission.title,
        description=mission.description,
        priority=core_priority_to_api(mission.priority),
        status=core_status_to_api(mission.status),
        intent_id=mission.intent_id,
        assigned_agents=list(mission.agents),
        tasks=[mission_task_to_schema(t) for t in mission.tasks],
        created_at=created,
        updated_at=updated,
    )


def domain_agent_to_schema(defn) -> AgentDefinitionSchema:
    """Convertit un AgentDefinition domaine (agents/base) vers schéma API."""
    status_map = {
        "ENABLED": ApiAgentStatus.ENABLED,
        "DISABLED": ApiAgentStatus.DISABLED,
        "MAINTENANCE": ApiAgentStatus.MAINTENANCE,
        "PLANNED": ApiAgentStatus.PLANNED,
    }
    return AgentDefinitionSchema(
        id=defn.id,
        name=defn.name,
        version=defn.version,
        domain=defn.domain,
        description=defn.description,
        status=status_map.get(defn.status, ApiAgentStatus.ENABLED),
        permissions=list(defn.permissions),
        tools=list(defn.tools),
        risk_level=ApiRiskLevel(defn.risk_level),
    )

def core_agent_definition_to_schema(defn: AgentDefinition) -> AgentDefinitionSchema:
    domain = defn.supported_domains[0] if defn.supported_domains else "general"
    status_map = {
        CoreAgentStatus.ONLINE: ApiAgentStatus.ENABLED,
        CoreAgentStatus.DEGRADED: ApiAgentStatus.ENABLED,
        CoreAgentStatus.OFFLINE: ApiAgentStatus.DISABLED,
        CoreAgentStatus.DISABLED: ApiAgentStatus.DISABLED,
        CoreAgentStatus.MAINTENANCE: ApiAgentStatus.MAINTENANCE,
    }
    return AgentDefinitionSchema(
        id=defn.agent_id,
        name=defn.name,
        version=defn.version,
        domain=domain,
        description=defn.description,
        status=status_map.get(defn.status, ApiAgentStatus.ENABLED),
        permissions=list(defn.permissions),
        tools=list(defn.tools),
        risk_level=core_risk_to_api(defn.risk_level),
    )


def tool_definition_to_schema(tool: ToolDefinition) -> ToolDefinitionSchema:
    return ToolDefinitionSchema(
        tool_id=tool.tool_id,
        name=tool.name,
        description=tool.description,
        permissions=list(tool.permissions),
        risk_level=core_risk_to_api(tool.risk_level),
        confirmation_required=tool.confirmation_required,
        agent_ids=list(tool.agent_ids),
        effects=list(tool.effects),
        error_codes=list(tool.error_codes),
        result_states=list(tool.result_states),
        timeout_ms=tool.timeout_ms,
        verification_required=tool.verification_required,
        idempotency_supported=tool.idempotency_supported,
    )


def skill_to_marketplace_item(manifest: SkillManifest) -> MarketplaceItemSchema:
    status_map = {
        SkillStatus.DRAFT: "DRAFT",
        SkillStatus.VALIDATED: "AVAILABLE",
        SkillStatus.PUBLISHED: "AVAILABLE",
        SkillStatus.DISABLED: "DISABLED",
    }
    return MarketplaceItemSchema(
        id=manifest.skill_id,
        type="skill",
        name=manifest.name,
        description=manifest.description,
        status=status_map.get(manifest.status, "DRAFT"),
        domain=manifest.connector_id,
    )


def connected_service_to_schema(service: ConnectedService) -> ConnectedAccountSchema:
    status_map = {
        ServiceConnectionStatus.CONNECTED: "CONNECTED",
        ServiceConnectionStatus.DISCONNECTED: "DISCONNECTED",
        ServiceConnectionStatus.LIMITED: "LIMITED",
        ServiceConnectionStatus.REQUIRES_AUTH: "REQUIRES_AUTH",
    }
    connected_at = (
        datetime.fromisoformat(service.connected_at.replace("Z", "+00:00"))
        if service.connected_at
        else datetime.now(UTC)
    )
    return ConnectedAccountSchema(
        account_id=service.service_id,
        provider=service.connector_id,
        label=service.label,
        scopes=list(service.scopes),
        connected_at=connected_at,
        status=status_map.get(service.status, service.status.value),
    )
