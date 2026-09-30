"""Routes /monitoring — données TESS Control Dashboard."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, status

from core.api.dependencies import UserDep
from core.monitoring.schemas import (
    AgentsHealthResponse,
    AlertsListResponse,
    DashboardSnapshotResponse,
    AgentMetricsSchema,
    MissionsMonitorResponse,
    MissionMonitorSchema,
    MonitoringAlertSchema,
    MonitorSeverity,
    SecurityEventSchema,
    SecurityMonitorResponse,
    SystemComponentSchema,
    SystemHealthMonitorResponse,
)

router = APIRouter()


def _get_monitoring(request: Request):
    tess = request.app.state.tess
    if tess.monitoring is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail="Monitoring non initialisé")
    return tess.monitoring


def _require(user: UserDep, permission: str) -> None:
    if not ({permission, "admin:*", "*"} & set(user.permissions)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Permission {permission} requise")


@router.get("/agents", response_model=AgentsHealthResponse)
async def agents_health(request: Request, user: UserDep) -> AgentsHealthResponse:
    _require(user, "monitoring:read")
    monitoring = _get_monitoring(request)
    data = await monitoring.agents_health()
    agents = [AgentMetricsSchema(**a) for a in data.get("agents", [])]
    return AgentsHealthResponse(
        agents=agents,
        total=data.get("total", 0),
        online=data.get("online", 0),
        degraded=data.get("degraded", 0),
        offline=data.get("offline", 0),
        checked_at=datetime.now(UTC),
    )


@router.get("/system", response_model=SystemHealthMonitorResponse)
async def system_health(request: Request, user: UserDep) -> SystemHealthMonitorResponse:
    _require(user, "monitoring:read")
    monitoring = _get_monitoring(request)
    data = await monitoring.system_health()
    return SystemHealthMonitorResponse(
        components=[SystemComponentSchema(**c) for c in data.get("components", [])],
        overall=data.get("overall", "OK"),
        checked_at=datetime.now(UTC),
    )


@router.get("/missions", response_model=MissionsMonitorResponse)
async def missions_monitor(request: Request, user: UserDep) -> MissionsMonitorResponse:
    _require(user, "monitoring:read")
    monitoring = _get_monitoring(request)
    data = await monitoring.missions_status()
    return MissionsMonitorResponse(
        total_tracked=data.get("total_tracked", 0),
        active=data.get("active", 0),
        blocked=data.get("blocked", 0),
        timeout_risk=data.get("timeout_risk", 0),
        escalated=data.get("escalated", 0),
        missions=[MissionMonitorSchema(**m) for m in data.get("missions", [])],
        checked_at=datetime.now(UTC),
    )


@router.get("/security", response_model=SecurityMonitorResponse)
async def security_monitor(request: Request, user: UserDep) -> SecurityMonitorResponse:
    _require(user, "monitoring:read")
    monitoring = _get_monitoring(request)
    data = await monitoring.security_status()
    return SecurityMonitorResponse(
        total_events=data.get("total_events", 0),
        critical=data.get("critical", 0),
        suspicious=data.get("suspicious", 0),
        recent=[SecurityEventSchema(**e) for e in data.get("recent", [])],
        checked_at=datetime.now(UTC),
    )


@router.get("/alerts", response_model=AlertsListResponse)
async def list_alerts(request: Request, user: UserDep, limit: int = 50) -> AlertsListResponse:
    _require(user, "monitoring:read")
    monitoring = _get_monitoring(request)
    data = await monitoring.list_alerts(limit=limit)
    alerts = [MonitoringAlertSchema(**a) for a in data.get("alerts", [])]
    return AlertsListResponse(
        alerts=alerts,
        critical_count=data.get("critical_count", 0),
        total=data.get("total", 0),
    )


@router.post("/patrol", response_model=AlertsListResponse)
async def run_patrol(request: Request, user: UserDep) -> AlertsListResponse:
    _require(user, "monitoring:control")
    monitoring = _get_monitoring(request)
    alerts_raw = await monitoring.patrol()
    alerts = [
        MonitoringAlertSchema(
            alert_id=a.alert_id,
            severity=MonitorSeverity(a.severity),
            anomaly_type=a.anomaly_type.value,
            source=a.source,
            message=a.message,
            timestamp=a.timestamp,
            correlation_id=a.correlation_id,
            metadata=a.metadata,
        )
        for a in alerts_raw
    ]
    return AlertsListResponse(
        alerts=alerts,
        critical_count=sum(1 for a in alerts if a.severity == MonitorSeverity.CRITICAL),
        total=len(alerts),
    )


@router.get("/dashboard", response_model=DashboardSnapshotResponse)
async def dashboard_snapshot(request: Request, user: UserDep) -> DashboardSnapshotResponse:
    _require(user, "monitoring:read")
    monitoring = _get_monitoring(request)
    data = await monitoring.dashboard_snapshot()

    system_data = data.get("system", {})
    missions_data = data.get("missions", {})
    security_data = data.get("security", {})

    return DashboardSnapshotResponse(
        agents=[AgentMetricsSchema(**a) for a in data.get("agents", [])],
        system=SystemHealthMonitorResponse(
            components=[SystemComponentSchema(**c) for c in system_data.get("components", [])],
            overall=system_data.get("overall", "OK"),
            checked_at=datetime.now(UTC),
        ),
        missions=MissionsMonitorResponse(
            total_tracked=missions_data.get("total_tracked", 0),
            active=missions_data.get("active", 0),
            blocked=missions_data.get("blocked", 0),
            timeout_risk=missions_data.get("timeout_risk", 0),
            escalated=missions_data.get("escalated", 0),
            missions=[MissionMonitorSchema(**m) for m in missions_data.get("missions", [])],
            checked_at=datetime.now(UTC),
        ),
        security=SecurityMonitorResponse(
            total_events=security_data.get("total_events", 0),
            critical=security_data.get("critical", 0),
            suspicious=security_data.get("suspicious", 0),
            recent=[SecurityEventSchema(**e) for e in security_data.get("recent", [])],
            checked_at=datetime.now(UTC),
        ),
        alerts=[MonitoringAlertSchema(**a) for a in data.get("alerts", [])],
        checked_at=datetime.now(UTC),
    )
