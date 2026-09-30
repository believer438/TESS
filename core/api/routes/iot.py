"""API d'ingestion IoT — validation avant bus et surveillance."""

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from core.api.dependencies import UserDep
from core.iot.service import SensorReading

router = APIRouter()


class IoTIngestResponse(BaseModel):
    accepted: bool
    duplicate: bool
    reading_id: str
    anomaly: bool = False
    observed_at: str | None = None


def _require(user: UserDep, permission: str) -> None:
    if not ({permission, "admin:*", "*"} & set(user.permissions)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Permission {permission} requise")


@router.post("/readings", response_model=IoTIngestResponse, status_code=202)
async def ingest_reading(reading: SensorReading, request: Request, user: UserDep) -> IoTIngestResponse:
    _require(user, "iot:ingest")
    service = getattr(request.app.state.tess, "iot", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Ingestion IoT indisponible")
    return IoTIngestResponse(**(await service.ingest(reading)))


@router.get("/snapshot")
async def iot_snapshot(request: Request, user: UserDep) -> dict:
    _require(user, "iot:read")
    service = getattr(request.app.state.tess, "iot", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Ingestion IoT indisponible")
    return service.snapshot()
