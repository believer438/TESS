"""Entrée interne signée pour rejouer les événements outbox."""

from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, Request

from core.events.bus import EventDeliveryError, EventEnvelope
from core.security.webhooks import WebhookReplayGuard, WebhookVerificationError, verify_webhook_signature

router = APIRouter(prefix="/internal/v1/events", tags=["internal-events"])
_replay_guard = WebhookReplayGuard(ttl_seconds=900, max_entries=50_000)


@router.post("/dispatch", status_code=202)
async def dispatch_event(event: EventEnvelope, request: Request) -> dict[str, str | bool]:
    body = await request.body()
    event_id = request.headers.get("X-TESS-Event-Id", event.event_id)
    timestamp = request.headers.get("X-TESS-Event-Timestamp", "")
    signature = request.headers.get("X-TESS-Event-Signature", "")
    try:
        verify_webhook_signature(
            body=body,
            event_id=event_id,
            timestamp=timestamp,
            signature=signature,
            secret=os.getenv("TESS_OUTBOX_DISPATCH_SECRET"),
        )
    except WebhookVerificationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    # Mark only after strict subscriber delivery succeeds. If publication
    # fails, the outbox worker must be able to retry the same signed event.
    if _replay_guard.is_seen(event_id):
        return {"accepted": True, "duplicate": True, "event_id": event_id}

    platform = getattr(request.app.state, "platform", None)
    event_bus = getattr(platform, "event_bus", None)
    if event_bus is None:
        raise HTTPException(status_code=503, detail="Event Bus indisponible")
    try:
        await event_bus.publish(event, persist=False, strict=True)
    except EventDeliveryError as exc:
        raise HTTPException(status_code=503, detail="Livraison événementielle incomplète") from exc
    _replay_guard.seen_or_mark(event_id)
    return {"accepted": True, "duplicate": False, "event_id": event_id}
