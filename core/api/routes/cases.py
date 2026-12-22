"""Consultation des dossiers automatiquement préparés par TESS."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from core.api.dependencies import UserDep

router = APIRouter()


def _orchestrator(request: Request):
    service = getattr(request.app.state.tess, "orchestrator", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Gestionnaire de dossiers indisponible")
    return service


class CaseEventRequest(BaseModel):
    details: dict = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, max_length=128)


class CaseAssignRequest(BaseModel):
    assignee: str = Field(min_length=1, max_length=128)
    service: str | None = Field(default=None, max_length=256)
    idempotency_key: str | None = Field(default=None, max_length=128)


class CaseReasonRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)
    idempotency_key: str | None = Field(default=None, max_length=128)


class CaseResolveRequest(BaseModel):
    summary: str = Field(min_length=1, max_length=2000)
    verified: bool = False
    idempotency_key: str | None = Field(default=None, max_length=128)


def _case_service(request: Request):
    service = getattr(_orchestrator(request), "case_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Gestionnaire de dossiers indisponible")
    return service


def _require_operator(user) -> None:
    allowed = (
        "admin" in user.roles
        or "operator" in user.roles
        or "emergency_operator" in user.roles
        or "case:operate" in user.permissions
        or "admin:*" in user.permissions
        or "*" in user.permissions
    )
    if not allowed:
        raise HTTPException(status_code=403, detail="Permission case:operate requise")


async def _mutate(request: Request, case_id: str, user_id: str, operation):
    try:
        case = await operation(_case_service(request), case_id, user_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if case is None:
        raise HTTPException(status_code=404, detail="Dossier introuvable")
    return case.model_dump(mode="json")


async def _operator_mutate(request: Request, case_id: str, user, operation):
    _require_operator(user)
    service = _case_service(request)
    case = await service.get_for_operator(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Dossier introuvable")
    try:
        updated = await operation(service, case, user.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Dossier introuvable")
    return updated.model_dump(mode="json")


@router.get("")
async def list_cases(request: Request, user: UserDep) -> list[dict]:
    """Liste les dossiers de l'utilisateur courant, jamais ceux d'un tiers."""
    return await _orchestrator(request).list_cases(user.user_id)


@router.get("/operations/queue")
async def operations_queue(request: Request, user: UserDep) -> dict:
    """Queue opérateur : aucun dossier d'un tiers n'est exposé aux usagers."""
    _require_operator(user)
    cases = await _case_service(request).list_for_operator()
    payload = [case.model_dump(mode="json") for case in cases]
    return {
        "cases": payload,
        "open_count": len(payload),
        "escalated_count": sum(case["status"] == "ESCALATED" for case in payload),
        "failed_or_unavailable_count": sum(
            case["status"] in {"FAILED", "UNAVAILABLE"} for case in payload
        ),
        "unacknowledged_alert_count": sum(
            any(
                communication.get("status") in {"PREPARED", "SENT", "DELIVERED"}
                for communication in case.get("communications", [])
            )
            for case in payload
        ),
    }


@router.get("/{case_id}")
async def get_case(case_id: str, request: Request, user: UserDep) -> dict:
    case = await _orchestrator(request).get_case(case_id, user.user_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Dossier introuvable")
    return case


@router.post("/{case_id}/events")
async def append_case_event(case_id: str, body: CaseEventRequest, request: Request, user: UserDep) -> dict:
    return await _mutate(
        request, case_id, user.user_id,
        lambda service, cid, uid: service.append_event(
            case_id=cid, user_id=uid, event_type="USER_UPDATE",
            details=body.details, idempotency_key=body.idempotency_key, actor_id=uid,
        ),
    )


@router.post("/{case_id}/assign")
async def assign_case(case_id: str, body: CaseAssignRequest, request: Request, user: UserDep) -> dict:
    return await _operator_mutate(
        request, case_id, user,
        lambda service, case, actor_id: service.assign(
            case_id=case.case_id, user_id=case.user_id, actor_id=actor_id,
            assignee=body.assignee, service=body.service,
            idempotency_key=body.idempotency_key,
        ),
    )


@router.post("/{case_id}/escalate")
async def escalate_case(case_id: str, body: CaseReasonRequest, request: Request, user: UserDep) -> dict:
    return await _operator_mutate(
        request, case_id, user,
        lambda service, case, actor_id: service.escalate(
            case_id=case.case_id, user_id=case.user_id, actor_id=actor_id,
            reason=body.reason, idempotency_key=body.idempotency_key,
        ),
    )


@router.post("/{case_id}/acknowledge")
async def acknowledge_case(case_id: str, body: CaseEventRequest, request: Request, user: UserDep) -> dict:
    channel = str(body.details.get("channel") or "in_app")
    return await _operator_mutate(
        request, case_id, user,
        lambda service, case, actor_id: service.acknowledge(
            case_id=case.case_id, user_id=case.user_id, actor_id=actor_id,
            channel=channel, idempotency_key=body.idempotency_key,
        ),
    )


@router.post("/{case_id}/resolve")
async def resolve_case(case_id: str, body: CaseResolveRequest, request: Request, user: UserDep) -> dict:
    return await _operator_mutate(
        request, case_id, user,
        lambda service, case, actor_id: service.resolve(
            case_id=case.case_id, user_id=case.user_id, actor_id=actor_id,
            summary=body.summary, verified=body.verified,
            idempotency_key=body.idempotency_key,
        ),
    )


@router.post("/{case_id}/reopen")
async def reopen_case(case_id: str, body: CaseReasonRequest, request: Request, user: UserDep) -> dict:
    return await _operator_mutate(
        request, case_id, user,
        lambda service, case, actor_id: service.reopen(
            case_id=case.case_id, user_id=case.user_id, actor_id=actor_id,
            reason=body.reason, idempotency_key=body.idempotency_key,
        ),
    )
