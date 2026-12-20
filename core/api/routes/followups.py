"""API des suivis événementiels TESS."""

from fastapi import APIRouter, HTTPException, Request
from datetime import datetime
from pydantic import BaseModel, Field

from core.api.dependencies import UserDep
from core.tasks.followups import FollowUp

router = APIRouter()


class FollowUpCreateRequest(BaseModel):
    description: str = Field(min_length=1, max_length=2000)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    mission_id: str | None = Field(default=None, max_length=128)
    task_id: str | None = Field(default=None, max_length=128)
    case_id: str | None = Field(default=None, max_length=128)
    session_id: str | None = Field(default=None, max_length=128)
    due_at: datetime | None = None
    watch_events: list[str] | None = None


@router.post("", response_model=FollowUp, status_code=201)
async def create_follow_up(body: FollowUpCreateRequest, request: Request, user: UserDep) -> FollowUp:
    try:
        return await request.app.state.tess.followups.create(
            user_id=user.user_id,
            description=body.description,
            idempotency_key=body.idempotency_key,
            mission_id=body.mission_id,
            task_id=body.task_id,
            case_id=body.case_id,
            session_id=body.session_id,
            due_at=body.due_at,
            watch_events=body.watch_events,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("", response_model=list[FollowUp])
async def list_follow_ups(request: Request, user: UserDep) -> list[FollowUp]:
    return await request.app.state.tess.followups.list_for_user(user.user_id)


@router.post("/{follow_up_id}/cancel", response_model=FollowUp)
async def cancel_follow_up(follow_up_id: str, request: Request, user: UserDep) -> FollowUp:
    item = await request.app.state.tess.followups.cancel(follow_up_id, user.user_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Suivi introuvable")
    return item


__all__ = ["router"]
