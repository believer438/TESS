"""Exposition des métriques runtime TESS pour la console et l'observabilité."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status

from core.api.dependencies import UserDep

router = APIRouter()


def _require_monitoring_read(user: UserDep) -> None:
    if not ({"monitoring:read", "admin:*", "*"} & set(user.permissions)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission monitoring:read requise",
        )


@router.get("")
async def metrics(request: Request, user: UserDep) -> dict:
    """Retourne uniquement les agrégats observables, jamais de secrets."""
    _require_monitoring_read(user)
    platform = getattr(request.app.state, "platform", None)
    monitoring = getattr(getattr(request.app.state, "tess", None), "monitoring", None)
    if monitoring is None:
        raise HTTPException(status_code=503, detail="Monitoring non initialisé")
    summary = await monitoring.metrics_store.summary()
    summary.update(
        {
            "database_available": bool(platform and platform.db_available),
            "service": request.app.state.settings.app_name,
        }
    )
    return summary

