"""API contrôlée de planification et de réception de coordination."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from core.api.dependencies import UserDep
from core.coordination.service import CoordinationService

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
    confirmation_token: str = Field(min_length=32, max_length=256)


class CoordinationResponseRequest(BaseModel):
    actor_id: str = Field(min_length=1, max_length=160)
    outcome: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=10000)
    evidence: list[dict] = Field(default_factory=list)


@router.post(
    "/plans",
    response_model=dict,
    status_code=201,
)
async def create_plan(body: CoordinationPlanRequest, request: Request, user: UserDep) -> dict:
    plan = await _service(request).create_plan(
        user_id=user.user_id,
        case_id=body.case_id,
        capability=body.capability,
        territory=body.territory,
        message=body.message,
    )
    return plan.public_payload()


@router.get(
    "/plans",
    response_model=list[dict],
)
async def list_plans(request: Request, user: UserDep) -> list[dict]:
    plans = await _service(request).list_for_user(user.user_id)
    return [plan.public_payload() for plan in plans]


@router.post("/plans/{request_id}/confirmation")
async def request_dispatch_confirmation(
    request_id: str,
    request: Request,
    response: Response,
    user: UserDep,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    if not {"*", "admin:*", "coordination:dispatch"}.intersection(user.permissions):
        raise HTTPException(status_code=403, detail="Permission coordination:dispatch requise")
    try:
        confirmation = await _service(request).request_dispatch_confirmation(request_id, user.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if confirmation is None:
        raise HTTPException(status_code=404, detail="Plan de coordination introuvable")
    return confirmation


@router.post(
    "/plans/{request_id}/dispatch",
    response_model=dict,
)
async def dispatch_plan(
    request_id: str,
    body: CoordinationDispatchRequest,
    request: Request,
    user: UserDep,
) -> dict:
    if not {"*", "admin:*", "coordination:dispatch"}.intersection(user.permissions):
        raise HTTPException(status_code=403, detail="Permission coordination:dispatch requise")
    try:
        plan = await _service(request).dispatch(
            request_id,
            user.user_id,
            confirmation_token=body.confirmation_token,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan de coordination introuvable")
    return plan.public_payload()


@router.post(
    "/plans/{request_id}/responses",
    response_model=dict,
)
async def record_response(request_id: str, body: CoordinationResponseRequest, request: Request, user: UserDep) -> dict:
    try:
        plan = await _service(request).record_response(
            request_id, user.user_id, actor_id=body.actor_id, outcome=body.outcome,
            message=body.message, evidence=body.evidence,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan de coordination introuvable")
    return plan.public_payload()
