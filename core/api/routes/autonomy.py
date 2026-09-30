"""Contrôle opérateur du runtime autonome — fail-safe et permissionné."""

from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from core.api.dependencies import UserDep

router = APIRouter()


class OperatorReason(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


class ApprovalDecisionRequest(BaseModel):
    approved: bool
    reason: str | None = Field(default=None, max_length=1000)


def _require(user: UserDep, permission: str) -> None:
    if not ({permission, "admin:*", "*"} & set(user.permissions)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission opérateur requise")


@router.get("/status")
async def autonomy_status(request: Request, user: UserDep) -> dict[str, Any]:
    _require(user, "autonomy:read")
    return request.app.state.tess.gatekeeper.snapshot()


@router.get("/approvals")
async def list_approvals(request: Request, user: UserDep) -> list[dict[str, Any]]:
    _require(user, "approvals:read")
    return [item.model_dump(mode="json") for item in request.app.state.tess.gatekeeper.approvals.list()]


@router.post("/stop")
async def stop_runtime(body: OperatorReason, request: Request, user: UserDep) -> dict[str, Any]:
    _require(user, "autonomy:control")
    await request.app.state.tess.gatekeeper.stop(body.reason, operator_id=user.user_id)
    return request.app.state.tess.gatekeeper.snapshot()


@router.post("/resume")
async def resume_runtime(request: Request, user: UserDep) -> dict[str, Any]:
    _require(user, "autonomy:control")
    await request.app.state.tess.gatekeeper.resume(operator_id=user.user_id)
    return request.app.state.tess.gatekeeper.snapshot()


@router.post("/lockdown")
async def lockdown_runtime(body: OperatorReason, request: Request, user: UserDep) -> dict[str, Any]:
    _require(user, "autonomy:control")
    await request.app.state.tess.gatekeeper.emergency_lockdown(body.reason, operator_id=user.user_id)
    return request.app.state.tess.gatekeeper.snapshot()


@router.post("/release-lockdown")
async def release_lockdown(request: Request, user: UserDep) -> dict[str, Any]:
    _require(user, "autonomy:control")
    await request.app.state.tess.gatekeeper.release_lockdown(operator_id=user.user_id)
    return request.app.state.tess.gatekeeper.snapshot()


@router.post("/approvals/{approval_id}")
async def decide_approval(
    approval_id: str,
    body: ApprovalDecisionRequest,
    request: Request,
    user: UserDep,
) -> dict[str, Any]:
    _require(user, "approvals:decide")
    try:
        result = await request.app.state.tess.gatekeeper.approvals.decide(
            approval_id,
            approved=body.approved,
            decided_by=user.user_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Approbation introuvable") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return result.model_dump(mode="json")
