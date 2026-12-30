"""Flux SSE des événements opérationnels appartenant à l'utilisateur courant."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from core.api.dependencies import UserDep
from core.events.bus import EventEnvelope, EventType

router = APIRouter()

_CLIENT_EVENT_TYPES = {
    EventType.MISSION_CREATED,
    EventType.NOTIFICATION_CREATED,
    EventType.CASE_CREATED,
    EventType.CASE_UPDATED,
    EventType.CASE_STATUS_CHANGED,
    EventType.REMINDER_DUE,
    EventType.FOLLOW_UP_TRIGGERED,
    EventType.MISSION_UPDATED,
    EventType.MISSION_COMPLETED,
    EventType.MISSION_FAILED,
    EventType.TASK_CREATED,
    EventType.TASK_ASSIGNED,
    EventType.TASK_COMPLETED,
    EventType.TASK_FAILED,
    EventType.MISSION_DELETED,
}
_CLIENT_EVENT_TYPE_NAMES = frozenset(str(value) for value in _CLIENT_EVENT_TYPES)


def event_is_visible_to_user(event: EventEnvelope, user_id: str) -> bool:
    """Contrôle centralisé de l'autorisation de diffusion SSE."""
    return (
        event.event_type in _CLIENT_EVENT_TYPE_NAMES
        and str(event.payload.get("user_id") or "") == user_id
    )


@router.get("/stream")
async def stream_events(request: Request, user: UserDep) -> StreamingResponse:
    """Diffuse les événements utiles à la console sans fuite inter-utilisateur."""
    queue: asyncio.Queue[EventEnvelope] = asyncio.Queue(maxsize=100)

    def on_event(event: EventEnvelope) -> None:
        if not event_is_visible_to_user(event, user.user_id):
            return
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            # La prochaine lecture REST reste la source de vérité; on évite
            # de bloquer le bus si un onglet ne lit plus son flux.
            try:
                queue.get_nowait()
                queue.put_nowait(event)
            except asyncio.QueueEmpty:
                pass

    platform = getattr(request.app.state, "platform", None)
    event_bus = getattr(platform, "event_bus", None)
    if event_bus is None:
        # Le runtime sans bootstrap ne peut pas fournir un flux vivant.
        return StreamingResponse(
            iter(("event: error\ndata: {\"message\": \"Event Bus indisponible\"}\n\n",)),
            media_type="text/event-stream",
            status_code=503,
        )
    unsubscribe = event_bus.subscribe("*", on_event)

    async def events():
        try:
            yield "data: " + json.dumps({"type": "connected"}) + "\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ":keep-alive\n\n"
                    continue
                yield "data: " + json.dumps(
                    {"type": "event", "event": event.model_dump(mode="json")},
                    ensure_ascii=False,
                ) + "\n\n"
        finally:
            unsubscribe()

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


__all__ = ["event_is_visible_to_user", "router"]
