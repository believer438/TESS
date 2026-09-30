"""Contrats versionnés du runtime autonome."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from core.types.common import RiskLevel


class GatekeeperState(StrEnum):
    RUNNING = "RUNNING"
    STOPPED = "STOPPED"
    DEGRADED = "DEGRADED"


class AutonomyLevel(StrEnum):
    OBSERVE = "OBSERVE"
    RECOMMEND = "RECOMMEND"
    REVERSIBLE = "REVERSIBLE"
    HUMAN_APPROVED = "HUMAN_APPROVED"
    SANDBOX = "SANDBOX"
    ADVANCED = "ADVANCED"


class AutonomyBudget(BaseModel):
    """Limites non négociables attachées à une mission."""

    max_steps: int = Field(default=32, ge=1, le=1000)
    max_parallel_steps: int = Field(default=8, ge=1, le=64)
    max_runtime_seconds: float = Field(default=300, gt=0, le=86_400)
    max_external_calls: int = Field(default=16, ge=0, le=500)
    max_retries_per_step: int = Field(default=2, ge=0, le=10)


class AutonomyStep(BaseModel):
    step_id: str = Field(min_length=1, max_length=128)
    agent_id: str = Field(min_length=1, max_length=128)
    action: str = Field(min_length=1, max_length=256)
    payload: dict[str, Any] = Field(default_factory=dict)
    risk_level: RiskLevel = RiskLevel.LOW
    requires_approval: bool = False
    depends_on: list[str] = Field(default_factory=list)
    autonomy_level: AutonomyLevel = AutonomyLevel.RECOMMEND
    resource_budget: dict[str, int] = Field(default_factory=dict)


class AutonomyPlan(BaseModel):
    mission_id: str = Field(min_length=1, max_length=128)
    tenant_id: str | None = None
    user_id: str | None = None
    correlation_id: str = Field(default_factory=lambda: f"corr_{uuid4().hex}")
    steps: list[AutonomyStep] = Field(default_factory=list)
    budget: AutonomyBudget = Field(default_factory=AutonomyBudget)
    human_supervision: bool = True


class ApprovalRequest(BaseModel):
    approval_id: str = Field(default_factory=lambda: f"approval_{uuid4().hex}")
    mission_id: str
    step_id: str
    agent_id: str
    action: str
    risk_level: RiskLevel
    reason: str
    status: str = "PENDING"
    requested_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    decided_by: str | None = None
    decided_at: datetime | None = None
