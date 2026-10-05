"""Health checks publics et diagnostics protégés de l'API."""

from __future__ import annotations

from fastapi import APIRouter, Request

from core.api.dependencies import UserDep
from core.api.schemas import HealthResponse, HealthStatus

router = APIRouter()


async def _runtime_dependencies(request: Request) -> dict[str, dict | str]:
    """Return non-sensitive runtime dependency state.

    Liveness only proves that the HTTP process is alive.  Readiness and the
    protected diagnostics endpoint must also expose whether the real database,
    cognitive provider, identity backend and configured vector store are
    usable.  In particular, a green process with an in-memory/heuristic
    fallback must not be mistaken for a fully operational TESS deployment.
    """
    platform = getattr(request.app.state, "platform", None)
    if platform is None:
        return {
            "database": {"status": "DOWN", "connected": False},
            "identity": {"status": "DOWN", "backend": "not_initialized"},
            "llm": {"status": "DOWN", "provider": None},
            "rag": {"status": "DOWN", "backend": None, "documents": None},
        }

    identity = await platform.identity.health()
    orchestrator = platform.orchestrator
    dialogue_llm = getattr(orchestrator, "_dialogue_llm", None)
    provider = getattr(dialogue_llm, "provider_name", None)
    gateway = getattr(orchestrator, "_llm_provider", None)
    snapshot_fn = getattr(gateway, "health_snapshot", None)
    llm_snapshot = snapshot_fn() if callable(snapshot_fn) else {}
    observed_status = llm_snapshot.get("status")
    llm_status = (
        "DEGRADED" if observed_status == "DEGRADED"
        else ("UP" if provider and provider != "heuristic" else "DEGRADED")
    )

    vector = getattr(getattr(orchestrator, "core", None), "memory", None)
    vector_store = getattr(vector, "vector", None)
    rag_backend = type(vector_store).__name__ if vector_store is not None else None
    rag_documents: int | None = None
    rag_status = "DOWN"
    if vector_store is not None:
        try:
            rag_documents = await vector_store.count()
            rag_status = "UP"
        except Exception:
            rag_status = "DEGRADED"

    return {
        "database": {"status": "UP" if platform.db_available else "DEGRADED", "connected": platform.db_available},
        "identity": identity,
        "llm": {
            "status": llm_status,
            "provider": llm_snapshot.get("provider") or provider,
            "last_success_at": llm_snapshot.get("last_success_at"),
            "last_error": llm_snapshot.get("last_error"),
            "last_model": llm_snapshot.get("last_model"),
            "last_duration_ms": llm_snapshot.get("last_duration_ms"),
            "last_call_status": llm_snapshot.get("last_call_status"),
            "last_usage": llm_snapshot.get("last_usage"),
        },
        "rag": {"status": rag_status, "backend": rag_backend, "documents": rag_documents},
    }


@router.get("/live")
async def liveness(request: Request) -> dict[str, str]:
    """Process liveness: no external dependency is required."""
    return {"status": "LIVE", "service": request.app.state.settings.app_name}


@router.get("/ready")
async def readiness(request: Request) -> dict:
    """Readiness reflects real dependencies, not only process bootstrap."""
    platform = getattr(request.app.state, "platform", None)
    dependencies = await _runtime_dependencies(request)
    agents = platform.agent_count() if platform else 0
    ready = bool(
        platform
        and agents > 0
        and dependencies["database"].get("status") == "UP"
        and dependencies["identity"].get("db_connected") is True
        and dependencies["llm"].get("status") == "UP"
        and dependencies["rag"].get("status") == "UP"
    )
    return {
        "status": "READY" if ready else "NOT_READY",
        "agents": agents,
        "dependencies": dependencies,
    }


@router.get("/dependencies")
async def dependencies(request: Request, _user: UserDep) -> dict:
    platform = getattr(request.app.state, "platform", None)
    orchestrator = getattr(getattr(request.app.state, "tess", None), "orchestrator", None)
    orchestration = await orchestrator.health() if orchestrator else {"status": "DEGRADED"}
    runtime = await _runtime_dependencies(request)
    return {
        "database": runtime["database"],
        "identity": runtime["identity"],
        "llm": runtime["llm"],
        "rag": runtime["rag"],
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
    runtime = await _runtime_dependencies(request)
    return {
        "status": "ONLINE" if platform and all(
            item.get("status") == "UP"
            for item in runtime.values()
            if isinstance(item, dict)
        ) else "DEGRADED",
        "components": [
            {"name": "identity", "status": "OK" if runtime["identity"].get("db_connected") else "DEGRADED"},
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
            {"name": "llm", "status": runtime["llm"].get("status", "DEGRADED")},
            {"name": "rag", "status": runtime["rag"].get("status", "DEGRADED")},
            {
                "name": "monitoring",
                "status": "OK" if monitoring else "DEGRADED",
            },
        ],
    }
