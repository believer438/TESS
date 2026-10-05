"""Transport externe réel, volontairement sans mode mock."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx

from core.coordination.service import CoordinationParticipant


class CommunicationTransportError(RuntimeError):
    pass


class WebhookCommunicationTransport:
    """Adaptateur vers un endpoint de messagerie configuré par l'opérateur.

    Le contrat attend HTTP 2xx et un ``delivery_id`` retourné par le service;
    un simple retour réseau ne devient donc jamais une preuve de livraison.
    """

    def __init__(self, endpoint: str, api_key: str | None = None, *, production: bool = True) -> None:
        parsed = urlparse(endpoint)
        if parsed.scheme != "https" and not (not production and parsed.hostname in {"localhost", "127.0.0.1"}):
            raise ValueError("Le transport de communication exige une URL HTTPS")
        if not parsed.netloc:
            raise ValueError("Endpoint de communication invalide")
        self.endpoint = endpoint
        self.api_key = api_key

    async def send(self, participant: CoordinationParticipant, *, message: str, request_id: str) -> dict[str, Any]:
        channel = participant.channels[0] if participant.channels else None
        address = participant.channel_addresses.get(channel, "") if channel else ""
        if not address:
            raise CommunicationTransportError("Aucun canal vérifié adressable pour l'acteur")
        headers = {"Content-Type": "application/json", "Idempotency-Key": request_id + ":" + participant.actor_id}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "type": "TESS_COORDINATION_REQUEST",
            "request_id": request_id,
            "recipient": {"actor_id": participant.actor_id, "channel": channel, "address": address},
            "message": message,
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(self.endpoint, json=payload, headers=headers)
        if response.status_code < 200 or response.status_code >= 300:
            raise CommunicationTransportError(f"Transport HTTP {response.status_code}")
        try:
            result = response.json()
        except ValueError as exc:
            raise CommunicationTransportError("Transport sans réponse JSON vérifiable") from exc
        delivery_id = result.get("delivery_id") if isinstance(result, dict) else None
        if not delivery_id:
            raise CommunicationTransportError("Transport sans delivery_id vérifiable")
        return {"delivery_id": str(delivery_id), "provider": result.get("provider", "configured_webhook")}


__all__ = ["CommunicationTransportError", "WebhookCommunicationTransport"]
