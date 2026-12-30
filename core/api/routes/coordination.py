"""API contrôlée de planification et de réception de coordination."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from core.api.dependencies import UserDep
from core.coordination.service import CoordinationRequest, CoordinationService

router = APIRouter()


def _service(request: Request) -> CoordinationService:
    service = getattr(request.app.state.tess, "coordination", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Coordination indisponible")
    return service


class CoordinationPlanRequest(BaseModel):
    case_id: str | None = None
    capability: str = Field(min_length=1, max_length=256)
    territory: str | None = Field(default=None, max_length=256)
    message: str = Field(min_length=1, max_length=10000)


class CoordinationDispatchRequest(BaseModel):
    confirmed: bool = False


class CoordinationResponseRequest(BaseModel):
    actor_id: str = Field(min_length=1, max_length=160)
    outcome: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=10000)
    evidence: list[dict] = Field(default_factory=list)


@router.post("/plans", response_model=CoordinationRequest, status_code=201)
async def create_plan(body: CoordinationPlanRequest, request: Request, user: UserDep) -> CoordinationRequest:
    return await _service(request).create_plan(
        user_id=user.user_id,
        case_id=body.case_id,
        capability=body.capability,
        territory=body.territory,
        message=body.message,
    )


@router.get("/plans", response_model=list[CoordinationRequest])
async def list_plans(request: Request, user: UserDep) -> list[CoordinationRequest]:
    return await _service(request).list_for_user(user.user_id)


@router.post("/plans/{request_id}/dispatch", response_model=CoordinationRequest)
async def dispatch_plan(
    request_id: str,
    body: CoordinationDispatchRequest,
    request: Request,
    user: UserDep,
) -> CoordinationRequest:
    if not {"*", "admin:*", "coordination:dispatch"}.intersection(user.permissions):
        raise HTTPException(status_code=403, detail="Permission coordination:dispatch requise")
    plan = await _service(request).dispatch(request_id, user.user_id, confirmed=body.confirmed)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan de coordination introuvable")
    return plan


@router.post("/plans/{request_id}/responses", response_model=CoordinationRequest)
async def record_response(request_id: str, body: CoordinationResponseRequest, request: Request, user: UserDep) -> CoordinationRequest:
    try:
        plan = await _service(request).record_response(
            request_id, user.user_id, actor_id=body.actor_id, outcome=body.outcome,
            message=body.message, evidence=body.evidence,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan de coordination introuvable")
    return plan
