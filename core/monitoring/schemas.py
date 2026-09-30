"""Schémas Pydantic — TESS Control Dashboard monitoring."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class MonitorSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class AgentMetricsSchema(BaseModel):
    agent_id: str
    status: str
    load: float = 0.0
    latency_ms: float = 0.0
    error_rate: float = 0.0
    last_heartbeat: datetime | None = None
    active_tasks: int = 0
    details: str = ""


class SystemComponentSchema(BaseModel):
    name: str
    status: str
    latency_ms: float | None = None
    details: str = ""


class MissionMonitorSchema(BaseModel):
    mission_id: str
    status: str
    blocked: bool = False
    timeout_risk: bool = False
    escalated: bool = False
    assigned_agents: list[str] = Field(default_factory=list)
    last_update: datetime | None = None
    block_reason: str | None = None


class SecurityEventSchema(BaseModel):
    event_id: str
    event_type: str
    actor_id: str | None = None
    resource: str
    severity: MonitorSeverity
    timestamp: datetime
    details: str = ""
    blocked: bool = False


class MonitoringAlertSchema(BaseModel):
    alert_id: str
    severity: MonitorSeverity
    anomaly_type: str
    source: str
    message: str
    timestamp: datetime
    correlation_id: str = "corr_monitoring"
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentsHealthResponse(BaseModel):
    agents: list[AgentMetricsSchema]
    total: int
    online: int
    degraded: int
    offline: int
    checked_at: datetime


class SystemHealthMonitorResponse(BaseModel):
    components: list[SystemComponentSchema]
    overall: str
    checked_at: datetime


class MissionsMonitorResponse(BaseModel):
    total_tracked: int
    active: int
    blocked: int
    timeout_risk: int
    escalated: int
    missions: list[MissionMonitorSchema]
    checked_at: datetime


class SecurityMonitorResponse(BaseModel):
    total_events: int
    critical: int
    suspicious: int
    recent: list[SecurityEventSchema]
    checked_at: datetime


class DashboardSnapshotResponse(BaseModel):
    agents: list[AgentMetricsSchema]
    system: SystemHealthMonitorResponse
    missions: MissionsMonitorResponse
    security: SecurityMonitorResponse
    alerts: list[MonitoringAlertSchema]
    checked_at: datetime


class AlertsListResponse(BaseModel):
    alerts: list[MonitoringAlertSchema]
    critical_count: int
    total: int
