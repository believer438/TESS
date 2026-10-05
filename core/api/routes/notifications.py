"""API des notifications in-app utilisateur."""

from fastapi import APIRouter, HTTPException, Request

from core.api.dependencies import UserDep
from core.notifications.service import Notification

router = APIRouter()


@router.get("", response_model=list[Notification])
async def list_notifications(request: Request, user: UserDep) -> list[Notification]:
    return await request.app.state.tess.notifications.list_for_user(user.user_id)


@router.post("/read-all")
async def mark_all_notifications_read(request: Request, user: UserDep) -> dict[str, int]:
    return {"updated": await request.app.state.tess.notifications.mark_all_read(user.user_id)}


@router.post("/{notification_id}/read", response_model=Notification)
async def mark_notification_read(notification_id: str, request: Request, user: UserDep) -> Notification:
    item = await request.app.state.tess.notifications.mark_read(notification_id, user.user_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Notification introuvable")
    return item


@router.delete("/{notification_id}", status_code=204)
async def archive_notification(notification_id: str, request: Request, user: UserDep) -> None:
    if not await request.app.state.tess.notifications.delete(notification_id, user.user_id):
        raise HTTPException(status_code=404, detail="Notification introuvable")


__all__ = ["router"]
