"""Frontière provider-neutral pour les messages entrants.

Les fournisseurs externes ne parlent jamais directement à un agent. Ils sont
normalisés ici, puis passent par l'OrchestratorService. Les sorties indiquent
explicitement leur état : cette couche ne prétend pas avoir envoyé un SMS,
appel ou message WhatsApp sans connecteur de sortie configuré.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from core.api.schemas import TraceContext, UserContext
from core.api.services.orchestrator import OrchestratorService
from core.events.bus import AsyncEventBus, create_event_envelope

ChannelName = Literal["sms", "whatsapp", "voice", "webchat", "in_app"]


class ChannelMessageStore(Protocol):
    async def claim(self, dedupe_key: str, message: "InboundChannelMessage") -> bool: ...


class InboundChannelMessage(BaseModel):
    """Message canonique produit par un adaptateur de canal."""

    provider: str = Field(min_length=1, max_length=64)
    channel: ChannelName
    external_message_id: str = Field(min_length=1, max_length=256)
    sender: str = Field(min_length=1, max_length=256)
    text: str = Field(min_length=1, max_length=8000)
    user_id: str | None = Field(default=None, max_length=255)
    locale: str = Field(default="fr-FR", max_length=32)
    metadata: dict[str, Any] = Field(default_factory=dict)


def normalize_channel_payload(provider: str, payload: dict[str, Any]) -> InboundChannelMessage | None:
    """Convertit les formes standard, Twilio et WhatsApp Cloud en contrat TESS."""
    if not isinstance(payload, dict):
        return None

    channel = payload.get("channel")
    message_id = payload.get("external_message_id") or payload.get("message_id")
    sender = payload.get("sender") or payload.get("from") or payload.get("From")
    text = payload.get("text") or payload.get("message") or payload.get("Body")

    # Twilio WhatsApp/SMS et webhooks simples.
    if provider.lower() in {"twilio", "sms", "telecom"}:
        channel = channel or ("whatsapp" if str(sender or "").startswith("whatsapp:") else "sms")
        message_id = message_id or payload.get("MessageSid")

    # WhatsApp Cloud API : entry[].changes[].value.messages[].
    messages = (
        payload.get("entry", [{}])[0]
        .get("changes", [{}])[0]
        .get("value", {})
        .get("messages", [])
        if isinstance(payload.get("entry"), list) and payload.get("entry")
        else []
    )
    if messages:
        item = messages[0]
        channel = "whatsapp"
        message_id = message_id or item.get("id")
        sender = sender or item.get("from")
        text = text or (item.get("text") or {}).get("body")

    if not channel or not message_id or not sender or not text:
        return None
    if channel not in {"sms", "whatsapp", "voice", "webchat", "in_app"}:
        return None
    return InboundChannelMessage(
        provider=provider,
        channel=channel,
        external_message_id=str(message_id),
        sender=str(sender),
        text=str(text),
        user_id=payload.get("user_id"),
        locale=str(payload.get("locale", "fr-FR")),
        metadata={"provider_payload_keys": sorted(payload.keys())},
    )


class ChannelIngressService:
    """Déduplique et route les messages entrants vers l'orchestrateur."""

    def __init__(
        self,
        orchestrator: OrchestratorService,
        event_bus: AsyncEventBus,
        store: ChannelMessageStore | None = None,
    ) -> None:
        self._orchestrator = orchestrator
        self._event_bus = event_bus
        self._store = store
        self._seen: set[str] = set()

    async def ingest(self, message: InboundChannelMessage) -> dict[str, Any]:
        dedupe_key = f"{message.provider}:{message.channel}:{message.external_message_id}"
        if self._store is not None:
            claimed = await self._store.claim(dedupe_key, message)
            if not claimed:
                return {"accepted": True, "duplicate": True, "external_message_id": message.external_message_id}
        else:
            if dedupe_key in self._seen:
                return {"accepted": True, "duplicate": True, "external_message_id": message.external_message_id}
            self._seen.add(dedupe_key)
            if len(self._seen) > 10000:
                self._seen = set(list(self._seen)[-5000:])

        session_key = hashlib.sha256(
            f"{message.channel}:{message.sender}".encode("utf-8")
        ).hexdigest()[:24]
        user = UserContext(
            user_id=message.user_id or f"channel_{session_key}",
            session_id=f"sess_{message.channel}_{session_key}",
            locale=message.locale,
            # Le rôle doit exister dans le PermissionEngine; les droits de
            # canal restent limités par la liste explicite ci-dessous.
            roles=["user"],
            permissions=["chat:write", "communication:read", "location:read", "geo:read"],
        )
        trace = TraceContext(
            request_id=f"req_channel_{session_key}",
            correlation_id=f"corr_channel_{session_key}",
        )
        await self._event_bus.publish(
            create_event_envelope(
                "channel.message.received",
                f"channel:{message.provider}",
                trace.correlation_id,
                {
                    "channel": message.channel,
                    "provider": message.provider,
                    "external_message_id": message.external_message_id,
                    "sender": message.sender,
                },
            )
        )
        response = await self._orchestrator.process_message(message.text, user, trace)
        return {
            "accepted": True,
            "duplicate": False,
            "channel": message.channel,
            "external_message_id": message.external_message_id,
            "response": response.model_dump(mode="json"),
            "outbound_delivery": {
                "status": "NOT_SENT",
                "reason": "Aucun provider de sortie activé dans ce mode",
                "channel": message.channel,
                "prepared_text": response.reply,
                "prepared_at": datetime.now(UTC).isoformat(),
            },
        }
