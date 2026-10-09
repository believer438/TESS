"""Contrats stables TESS Core — modèles Pydantic."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class RiskLevel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class MissionPriority(StrEnum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"


class MissionStatus(StrEnum):
    CREATED = "CREATED"
    CLASSIFIED = "CLASSIFIED"
    PLANNED = "PLANNED"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    AUTHORIZED = "AUTHORIZED"
    RUNNING = "RUNNING"
    WAITING_EXTERNAL_SERVICE = "WAITING_EXTERNAL_SERVICE"
    WAITING_HUMAN = "WAITING_HUMAN"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class ExecutionStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    WAITING_EXTERNAL = "WAITING_EXTERNAL"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    SKIPPED = "SKIPPED"


class AgentStatus(StrEnum):
    ONLINE = "ONLINE"
    DEGRADED = "DEGRADED"
    OFFLINE = "OFFLINE"
    DISABLED = "DISABLED"
    MAINTENANCE = "MAINTENANCE"


class OrchestratorPhase(StrEnum):
    UNDERSTAND = "UNDERSTAND"
    CONTEXT = "CONTEXT"
    RISK = "RISK"
    VERIFY = "VERIFY"
    PLAN = "PLAN"
    ORCHESTRATE = "ORCHESTRATE"
    SUPERVISE = "SUPERVISE"
    REPORT = "REPORT"


class TraceContext(BaseModel):
    request_id: str
    correlation_id: str
    mission_id: str | None = None
    task_id: str | None = None
    event_id: str | None = None
    tool_call_id: str | None = None


class Intent(BaseModel):
    intent_id: str
    raw_text: str
    classified_domain: str
    confidence: float = Field(ge=0.0, le=1.0)
    risk_level: RiskLevel
    requires_confirmation: bool = False
    suggested_agents: list[str] = Field(default_factory=list)
    entities: dict[str, Any] = Field(default_factory=dict)


class PolicyDecision(BaseModel):
    allowed: bool
    requires_confirmation: bool = False
    requires_authentication: bool = False
    requires_human_escalation: bool = False
    reason: str = ""
    applied_policies: list[str] = Field(default_factory=list)


class AgentRouteResult(BaseModel):
    agent_id: str
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str


class AgentHandleInput(BaseModel):
    intent: str
    context: dict[str, Any] = Field(default_factory=dict)
    mission_id: str
    task_id: str | None = None


class AgentHandleResult(BaseModel):
    agent_id: str
    status: str  # ACCEPTED | REJECTED | DELEGATED | COMPLETED | FAILED
    message: str = ""
    delegated_to: list[str] = Field(default_factory=list)
    output: dict[str, Any] = Field(default_factory=dict)


class OrchestratorResult(BaseModel):
    intent: Intent
    mission_id: str
    routed_agents: list[AgentRouteResult]
    policy: PolicyDecision
    events_emitted: list[str] = Field(default_factory=list)
    phases_completed: list[OrchestratorPhase] = Field(default_factory=list)
    report: dict[str, Any] = Field(default_factory=dict)


class EventEnvelope(BaseModel):
    """Contrat d'événement versionné — alias partagé avec core.events.bus."""

    event_id: str
    event_type: str
    version: int = 1
    timestamp: str
    producer: str
    correlation_id: str
    causation_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class ToolDefinition(BaseModel):
    """Définition d'un tool enregistrable."""

    tool_id: str
    name: str
    description: str = ""
    agent_ids: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.LOW
    confirmation_required: bool = False
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    # Métadonnées déterministes utilisées par Tool Discovery. Elles évitent
    # d'envoyer tout le catalogue d'outils au modèle ou de deviner les
    # prérequis à l'exécution.
    keywords: list[str] = Field(default_factory=list)
    required_inputs: list[str] = Field(default_factory=list)
    effects: list[str] = Field(default_factory=list)
    error_codes: list[str] = Field(default_factory=list)
    result_states: list[str] = Field(default_factory=list)
    timeout_ms: int = Field(default=10000, ge=100, le=300000)
    verification_required: bool = False
    idempotency_supported: bool = False
