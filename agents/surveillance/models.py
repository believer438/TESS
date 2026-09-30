"""Modèles partagés — équipe Surveillance & Monitoring (SRE)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

AgentHealthStatus = Literal["ONLINE", "DEGRADED", "OFFLINE", "OVERLOADED"]
ComponentStatus = Literal["OK", "DEGRADED", "OFFLINE"]
AlertSeverity = Literal["INFO", "WARNING", "CRITICAL"]


class AnomalyType(StrEnum):
    AGENT_OFFLINE = "agent_offline"
    AGENT_OVERLOADED = "agent_overloaded"
    HIGH_ERROR_RATE = "high_error_rate"
    MISSION_STUCK = "mission_stuck"
    MISSION_TIMEOUT = "mission_timeout"
    SYSTEM_DEGRADED = "system_degraded"
    UNAUTHORIZED_ACCESS = "unauthorized_access"
    SUSPICIOUS_ACTIVITY = "suspicious_activity"


@dataclass
class AgentHealthMetrics:
    """Métriques §79 — status, load, latency, error_rate, last_heartbeat, active_tasks."""

    agent_id: str
    status: AgentHealthStatus = "ONLINE"
    load: float = 0.0
    latency_ms: float = 0.0
    error_rate: float = 0.0
    last_heartbeat: datetime | None = None
    active_tasks: int = 0
    details: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "status": self.status,
            "load": round(self.load, 3),
            "latency_ms": round(self.latency_ms, 2),
            "error_rate": round(self.error_rate, 4),
            "last_heartbeat": self.last_heartbeat.isoformat() if self.last_heartbeat else None,
            "active_tasks": self.active_tasks,
            "details": self.details,
        }


@dataclass
class SystemComponentHealth:
    """Santé d'un composant système §78."""

    name: str
    status: ComponentStatus = "OK"
    latency_ms: float | None = None
    details: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "latency_ms": self.latency_ms,
            "details": self.details,
        }


@dataclass
class MissionMonitorState:
    """État de surveillance d'une mission."""

    mission_id: str
    status: str
    blocked: bool = False
    timeout_risk: bool = False
    escalated: bool = False
    assigned_agents: list[str] = field(default_factory=list)
    last_update: datetime | None = None
    block_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "mission_id": self.mission_id,
            "status": self.status,
            "blocked": self.blocked,
            "timeout_risk": self.timeout_risk,
            "escalated": self.escalated,
            "assigned_agents": self.assigned_agents,
            "last_update": self.last_update.isoformat() if self.last_update else None,
            "block_reason": self.block_reason,
        }


@dataclass
class SecurityEvent:
    """Événement de sécurité détecté."""

    event_id: str
    event_type: str
    actor_id: str | None
    resource: str
    severity: AlertSeverity
    timestamp: datetime
    details: str = ""
    blocked: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "actor_id": self.actor_id,
            "resource": self.resource,
            "severity": self.severity,
            "timestamp": self.timestamp.isoformat(),
            "details": self.details,
            "blocked": self.blocked,
        }


@dataclass
class MonitoringAlert:
    """Alerte émise par la couche surveillance."""

    alert_id: str
    severity: AlertSeverity
    anomaly_type: AnomalyType
    source: str
    message: str
    timestamp: datetime
    correlation_id: str = "corr_monitoring"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "alert_id": self.alert_id,
            "severity": self.severity,
            "anomaly_type": self.anomaly_type.value,
            "source": self.source,
            "message": self.message,
            "timestamp": self.timestamp.isoformat(),
            "correlation_id": self.correlation_id,
            "metadata": self.metadata,
        }
