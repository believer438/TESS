"""Frontière des webhooks externes — signature, replay et Event Bus."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from core.config.settings import get_settings
from core.communication.channels import normalize_channel_payload
from core.events.bus import create_event_envelope
from core.security.input_safety import redact_secrets
from core.security.webhooks import WebhookReplayGuard, WebhookVerificationError, verify_webhook_signature
from core.coordination.service import CoordinationService

router = APIRouter()
_replay_guard = WebhookReplayGuard()


@router.post("/coordination/{provider}", status_code=202)
async def receive_coordination_webhook(provider: str, request: Request) -> dict[str, Any]:
    """Réceptionne une réponse de transport et la rattache à son plan signé."""
    event_id = request.headers.get("X-TESS-Webhook-Id", "")
    timestamp = request.headers.get("X-TESS-Webhook-Timestamp", "")
    signature = request.headers.get("X-TESS-Webhook-Signature", "")
    body = await request.body()
    try:
        verify_webhook_signature(
            body=body, event_id=event_id, timestamp=timestamp, signature=signature,
            secret=get_settings().security.webhook_signing_secret,
        )
    except WebhookVerificationError as exc:
        status = 503 if "non configuré" in str(exc) else 401
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    if _replay_guard.seen_or_mark(event_id):
        return {"accepted": True, "duplicate": True, "event_id": event_id}
    try:
        payload = json.loads(body.decode("utf-8")) if body else {}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Payload JSON invalide") from exc
    if not isinstance(payload, dict) or payload.get("type") != "TESS_COORDINATION_RESPONSE":
        raise HTTPException(status_code=400, detail="Réponse de coordination invalide")
    coordination = getattr(getattr(request.app.state, "tess", None), "coordination", None)
    if not isinstance(coordination, CoordinationService):
        raise HTTPException(status_code=503, detail="Coordination indisponible")
    request_id = str(payload.get("request_id") or "")
    actor_id = str(payload.get("actor_id") or "")
    outcome = str(payload.get("outcome") or "")
    message = str(payload.get("message") or "")
    if not request_id or not actor_id or not outcome or not message:
        raise HTTPException(status_code=422, detail="request_id, actor_id, outcome et message sont requis")
    plan = await coordination.get_by_request_id(request_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan de coordination introuvable")
    is_duplicate = any(item.get("external_event_id") == event_id for item in plan.audit)
    try:
        updated = await coordination.record_response(
            request_id, plan.user_id, actor_id=actor_id, outcome=outcome,
            message=message, evidence=payload.get("evidence") if isinstance(payload.get("evidence"), list) else [],
            external_event_id=event_id,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {
        "accepted": True,
        "duplicate": is_duplicate,
        "event_id": event_id,
        "request_id": request_id,
        "status": updated.status.value if updated else "UNKNOWN",
        "provider": provider,
    }


@router.post("/{provider}", status_code=202)
async def receive_webhook(provider: str, request: Request) -> dict[str, Any]:
    event_id = request.headers.get("X-TESS-Webhook-Id", "")
    timestamp = request.headers.get("X-TESS-Webhook-Timestamp", "")
    signature = request.headers.get("X-TESS-Webhook-Signature", "")
    body = await request.body()
    settings = get_settings().security
    try:
        verify_webhook_signature(
            body=body,
            event_id=event_id,
            timestamp=timestamp,
            signature=signature,
            secret=settings.webhook_signing_secret,
        )
    except WebhookVerificationError as exc:
        status = 503 if "non configuré" in str(exc) else 401
        raise HTTPException(status_code=status, detail=str(exc)) from exc

    try:
        payload = json.loads(body.decode("utf-8")) if body else {}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Payload JSON invalide") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload webhook objet requis")

    platform = getattr(request.app.state, "platform", None)
    event_bus = getattr(platform, "event_bus", None)
    if event_bus is None:
        raise HTTPException(status_code=503, detail="Event Bus indisponible")
    if _replay_guard.seen_or_mark(event_id):
        return {"accepted": True, "duplicate": True, "event_id": event_id}
    event = create_event_envelope(
        "webhook.received",
        f"webhook:{provider}",
        event_id,
        {"provider": provider, "webhook_id": event_id, "payload": redact_secrets(payload)},
    )
    await event_bus.publish(event)
    channel_ingress = getattr(getattr(request.app.state, "tess", None), "channel_ingress", None)
    channel_message = normalize_channel_payload(provider, payload)
    channel_result = None
    if channel_ingress is not None and channel_message is not None:
        channel_result = await channel_ingress.ingest(channel_message)
    result: dict[str, Any] = {
        "accepted": True,
        "duplicate": False,
        "event_id": event_id,
        "bus_event_id": event.event_id,
    }
    if channel_result is not None:
        result["channel"] = channel_result
    return result
