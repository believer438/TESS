"""API des rappels — suivi utilisateur, sans envoi externe implicite."""

from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from core.api.dependencies import UserDep
from core.tasks.reminders import Reminder

router = APIRouter()


class ReminderCreateRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    due_at: datetime
    channel: str = Field(default="in_app", pattern=r"^[a-z_]{2,32}$")
    mission_id: str | None = Field(default=None, max_length=128)
    metadata: dict = Field(default_factory=dict)


@router.post("", response_model=Reminder, status_code=201)
async def create_reminder(body: ReminderCreateRequest, request: Request, user: UserDep) -> Reminder:
    try:
        return await request.app.state.tess.reminders.create(
            user_id=user.user_id,
            message=body.message,
            due_at=body.due_at,
            channel=body.channel,
            mission_id=body.mission_id,
            metadata=body.metadata,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("", response_model=list[Reminder])
async def list_reminders(request: Request, user: UserDep) -> list[Reminder]:
    return await request.app.state.tess.reminders.list_for_user(user.user_id)


@router.post("/tick", response_model=list[Reminder])
async def tick_reminders(request: Request, user: UserDep) -> list[Reminder]:
    return await request.app.state.tess.reminders.tick(user_id=user.user_id)


@router.post("/{reminder_id}/complete", response_model=Reminder)
async def complete_reminder(reminder_id: str, request: Request, user: UserDep) -> Reminder:
    reminder = await request.app.state.tess.reminders.complete(reminder_id, user.user_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Rappel introuvable")
    return reminder


@router.post("/{reminder_id}/cancel", response_model=Reminder)
async def cancel_reminder(reminder_id: str, request: Request, user: UserDep) -> Reminder:
    reminder = await request.app.state.tess.reminders.cancel(reminder_id, user.user_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Rappel introuvable")
    return reminder


__all__ = ["router"]
