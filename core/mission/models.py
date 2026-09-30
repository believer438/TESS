"""Modèles Mission et Task — Pydantic."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from core.events.bus import EventEnvelope
from core.types.common import ExecutionStatus, MissionPriority, MissionStatus, TraceContext


class MissionType(StrEnum):
    GENERAL = "GENERAL"
    FIRE_EMERGENCY = "FIRE_EMERGENCY"
    MEDICAL_ASSISTANCE = "MEDICAL_ASSISTANCE"
    LEGAL_ASSISTANCE = "LEGAL_ASSISTANCE"
    NAVIGATION = "NAVIGATION"
    COMMERCE = "COMMERCE"
    BANKING = "BANKING"
    HOME_AUTOMATION = "HOME_AUTOMATION"
    COMMUNICATION = "COMMUNICATION"
    TRAFFIC = "TRAFFIC"


class MissionTask(BaseModel):
    """Tâche atomique dans une mission."""

    task_id: str = Field(default_factory=lambda: f"tsk_{uuid4().hex[:12]}")
    mission_id: str = ""
    capability: str = ""
    assigned_agent: str = ""
    dependencies: list[str] = Field(default_factory=list)
    priority: MissionPriority = MissionPriority.P3
    timeout_seconds: int = 60
    status: ExecutionStatus = ExecutionStatus.PENDING
    input: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    error: str | None = None
    started_at: str | None = None
    completed_at: str | None = None


class Mission(BaseModel):
    """Mission TESS — unité opérationnelle traçable."""

    mission_id: str = Field(default_factory=lambda: f"msn_{uuid4().hex[:12]}")
    type: MissionType = MissionType.GENERAL
    title: str = ""
    description: str = ""
    priority: MissionPriority = MissionPriority.P3
    status: MissionStatus = MissionStatus.CREATED
    user_id: str = ""
    intent_id: str = ""
    agents: list[str] = Field(default_factory=list)
    tasks: list[MissionTask] = Field(default_factory=list)
    events: list[EventEnvelope] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)
    results: dict[str, Any] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    updated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    trace: TraceContext | None = None


class CreateMissionInput(BaseModel):
    """Entrée de création de mission."""

    title: str
    description: str
    type: MissionType = MissionType.GENERAL
    priority: MissionPriority = MissionPriority.P3
    user_id: str
    intent_id: str
    agents: list[str] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)
    trace: TraceContext | None = None
