"""Pydantic contracts for Phase 0.

These models describe boundaries only. They deliberately do not implement
domain decisions, provider calls, authentication, or side effects.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RiskLevel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class AgentStatus(StrEnum):
    ONLINE = "ONLINE"
    DEGRADED = "DEGRADED"
    OFFLINE = "OFFLINE"
    DISABLED = "DISABLED"
    MAINTENANCE = "MAINTENANCE"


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


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


_SECRET_FIELD = re.compile(
    r"(password|passwd|pin|private[_-]?key|secret|api[_-]?key|access[_-]?token|refresh[_-]?token)",
    re.IGNORECASE,
)


def _reject_secret_keys(value: Any) -> Any:
    if isinstance(value, dict):
        for key, nested in value.items():
            if _SECRET_FIELD.search(str(key)):
                raise ValueError(f"secret-bearing field is forbidden in contracts: {key}")
            _reject_secret_keys(nested)
    elif isinstance(value, list):
        for nested in value:
            _reject_secret_keys(nested)
    return value


class HealthSnapshot(ContractModel):
    service: str
    status: Literal["ONLINE", "DEGRADED", "OFFLINE"]
    version: str
    active_tasks: int = Field(default=0, ge=0)
    latency_ms: float | None = Field(default=None, ge=0)
    checked_at: datetime = Field(default_factory=utc_now)


class AgentManifest(ContractModel):
    agent_id: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    description: str = Field(min_length=1)
    capabilities: tuple[str, ...] = ()
    supported_domains: tuple[str, ...] = ()
    permissions: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    risk_level: RiskLevel = RiskLevel.LOW
    data_requirements: tuple[str, ...] = ()
    human_escalation_rules: tuple[str, ...] = ()
    health_endpoint: str | None = None
    execution_endpoint: str | None = None
    timeout_ms: int = Field(default=10_000, gt=0, le=300_000)
    owner: str = Field(min_length=1)
    status: AgentStatus = AgentStatus.DISABLED


class ToolManifest(ContractModel):
    tool_id: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    description: str = Field(min_length=1)
    input_schema_ref: str = Field(min_length=1)
    output_schema_ref: str = Field(min_length=1)
    permissions: tuple[str, ...] = ()
    risk_level: RiskLevel = RiskLevel.LOW
    side_effects: bool = False
    confirmation_required: bool = False
    authentication_required: bool = False
    timeout_ms: int = Field(default=10_000, gt=0, le=300_000)
    rate_limit_per_minute: int = Field(default=60, gt=0)
    status: Literal["ENABLED", "DISABLED", "DEPRECATED"] = "DISABLED"

    @model_validator(mode="after")
    def side_effects_require_confirmation(self) -> "ToolManifest":
        if self.side_effects and not self.confirmation_required:
            raise ValueError("side-effect tools must require confirmation")
        return self


class TaskSpec(ContractModel):
    task_id: str = Field(default_factory=lambda: new_id("task"))
    mission_id: str
    capability: str
    assigned_agent: str | None = None
    dependencies: tuple[str, ...] = ()
    priority: Literal["LOW", "NORMAL", "HIGH", "CRITICAL"] = "NORMAL"
    timeout_ms: int = Field(default=30_000, gt=0, le=900_000)
    retry_limit: int = Field(default=0, ge=0, le=5)
    input: dict[str, Any] = Field(default_factory=dict)

    @field_validator("input")
    @classmethod
    def input_cannot_contain_secrets(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _reject_secret_keys(value)


class MissionSpec(ContractModel):
    mission_id: str = Field(default_factory=lambda: new_id("mission"))
    requester_user_id: str
    goal: str = Field(min_length=1, max_length=10_000)
    status: MissionStatus = MissionStatus.CREATED
    risk_level: RiskLevel = RiskLevel.LOW
    priority: Literal["LOW", "NORMAL", "HIGH", "CRITICAL"] = "NORMAL"
    context: dict[str, Any] = Field(default_factory=dict)
    tasks: tuple[TaskSpec, ...] = ()
    request_id: str = Field(default_factory=lambda: new_id("request"))
    correlation_id: str = Field(default_factory=lambda: new_id("corr"))
    created_at: datetime = Field(default_factory=utc_now)

    @field_validator("context")
    @classmethod
    def context_cannot_contain_secrets(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _reject_secret_keys(value)


class EventEnvelope(ContractModel):
    event_id: str = Field(default_factory=lambda: new_id("event"))
    event_type: str = Field(min_length=1)
    version: int = Field(default=1, gt=0)
    occurred_at: datetime = Field(default_factory=utc_now)
    producer: str = Field(min_length=1)
    correlation_id: str = Field(min_length=1)
    causation_id: str | None = None
    mission_id: str | None = None
    task_id: str | None = None
    payload: dict[str, Any]

    @field_validator("payload")
    @classmethod
    def payload_cannot_contain_secrets(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _reject_secret_keys(value)


class PolicyDecision(ContractModel):
    decision_id: str = Field(default_factory=lambda: new_id("decision"))
    allowed: bool
    reason_code: str
    policy_ids: tuple[str, ...] = ()
    requires_approval: bool = False
    requires_step_up_auth: bool = False
    expires_at: datetime | None = None


class AuditRecord(ContractModel):
    audit_id: str = Field(default_factory=lambda: new_id("audit"))
    actor_type: str
    actor_id: str | None = None
    action: str
    resource_type: str
    resource_id: str | None = None
    agent_id: str | None = None
    tool_id: str | None = None
    policy_id: str | None = None
    authorization_id: str | None = None
    result_status: Literal["ALLOWED", "DENIED", "ERROR", "PENDING"]
    reason: str
    request_id: str
    correlation_id: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)

    @field_validator("metadata")
    @classmethod
    def metadata_cannot_contain_secrets(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _reject_secret_keys(value)