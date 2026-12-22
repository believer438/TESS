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

    # Reserve atomically so concurrent duplicate requests cannot fan out twice.
    # In-flight/failed requests return 503, allowing the outbox to retry safely.
    claim = _replay_guard.claim(event_id)
    if claim == "seen":
        return {"accepted": True, "duplicate": True, "event_id": event_id}
    if claim in {"processing", "full"}:
        raise HTTPException(
            status_code=503,
            detail="Livraison événementielle déjà en cours ou saturée",
        )

    platform = getattr(request.app.state, "platform", None)
    event_bus = getattr(platform, "event_bus", None)
    if event_bus is None:
        _replay_guard.release(event_id)
        raise HTTPException(status_code=503, detail="Event Bus indisponible")
    delivered = False
    try:
        await event_bus.publish(event, persist=False, strict=True)
    except EventDeliveryError as exc:
        raise HTTPException(status_code=503, detail="Livraison événementielle incomplète") from exc
    else:
        delivered = True
    finally:
        if delivered:
            _replay_guard.complete(event_id)
        else:
            _replay_guard.release(event_id)
    return {"accepted": True, "duplicate": False, "event_id": event_id}
