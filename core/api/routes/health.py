"""Health checks publics et diagnostics protégés de l'API."""

from __future__ import annotations

from fastapi import APIRouter, Request

from core.api.dependencies import UserDep
from core.api.schemas import HealthResponse, HealthStatus

router = APIRouter()


@router.get("/live")
async def liveness(request: Request) -> dict[str, str]:
    """Process liveness: no external dependency is required."""
    return {"status": "LIVE", "service": request.app.state.settings.app_name}


@router.get("/ready")
async def readiness(request: Request) -> dict:
    """Readiness reflects whether the platform bootstrap completed."""
    platform = getattr(request.app.state, "platform", None)
    ready = platform is not None and platform.agent_count() > 0
    return {"status": "READY" if ready else "NOT_READY", "agents": platform.agent_count() if platform else 0}


@router.get("/dependencies")
async def dependencies(request: Request, _user: UserDep) -> dict:
    platform = getattr(request.app.state, "platform", None)
    orchestrator = getattr(getattr(request.app.state, "tess", None), "orchestrator", None)
    orchestration = await orchestrator.health() if orchestrator else {"status": "DEGRADED"}
    return {
        "database": "UP" if platform and platform.db_available else "DEGRADED",
        "redis": "OPTIONAL",
        "orchestrator": orchestration,
    }


@router.get("", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    settings = request.app.state.settings
    return HealthResponse(
        service="tess-api-gateway",
        status=HealthStatus.ONLINE,
        version=settings.app_version,
    )


@router.get("/system")
async def system_health(request: Request, _user: UserDep) -> dict:
    platform = request.app.state.platform
    monitoring = request.app.state.tess.monitoring
    return {
        "status": "ONLINE" if platform else "DEGRADED",
        "components": [
            {"name": "identity", "status": "OK"},
            {"name": "orchestrator", "status": "OK"},
            {"name": "policy", "status": "OK"},
            {
                "name": "agent_registry",
                "status": "OK" if platform and platform.agent_count() > 0 else "DEGRADED",
            },
            {
                "name": "database",
                "status": "OK" if platform and platform.db_available else "DEGRADED",
            },
            {
                "name": "monitoring",
                "status": "OK" if monitoring else "DEGRADED",
            },
        ],
    }
