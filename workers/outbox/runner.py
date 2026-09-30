"""Runner outbox configurable, sans fournisseur externe implicite."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from collections.abc import Callable
from urllib.request import Request, urlopen

from core.database.connection import DatabaseManager
from core.events.bus import EventEnvelope
from core.events.outbox import PostgresOutboxStore
from core.events.outbox_worker import OutboxWorker


def event_signature(body: bytes, secret: str, timestamp: str | None = None) -> str:
    material = (timestamp.encode("ascii") + b"." + body) if timestamp else body
    return "v1=" + hmac.new(secret.encode("utf-8"), material, hashlib.sha256).hexdigest()


class HttpEventDispatcher:
    """Dispatcher HTTP signé vers un service interne TESS configuré."""

    def __init__(self, url: str, secret: str, *, transport: Callable | None = None) -> None:
        if not url:
            raise ValueError("TESS_OUTBOX_DISPATCH_URL requis en mode outbox")
        if not secret:
            raise ValueError("TESS_OUTBOX_DISPATCH_SECRET requis en mode outbox")
        self.url = url
        self.secret = secret
        self._transport = transport or self._send

    def _send(self, request: Request):
        with urlopen(request, timeout=15) as response:
            return response.status

    async def __call__(self, event: EventEnvelope) -> None:
        body = json.dumps(event.model_dump(mode="json"), separators=(",", ":")).encode("utf-8")
        timestamp = str(int(time.time()))
        request = Request(
            self.url,
            data=body,
            method="POST",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "X-TESS-Event-Id": event.event_id,
                "X-TESS-Event-Timestamp": timestamp,
                "X-TESS-Event-Signature": event_signature(body, self.secret, timestamp),
            },
        )
        status = await asyncio.to_thread(self._transport, request)
        if not 200 <= int(status) < 300:
            raise RuntimeError(f"Dispatcher événements HTTP: statut {status}")


async def run_postgres_outbox(
    stop: asyncio.Event,
    manager: DatabaseManager,
    *,
    dispatch_url: str,
    dispatch_secret: str,
    poll_seconds: float = 1.0,
) -> None:
    """Lance la boucle durable ; l'appelant contrôle le cycle de vie DB."""
    store = PostgresOutboxStore(manager)
    worker = OutboxWorker(store, HttpEventDispatcher(dispatch_url, dispatch_secret))
    await worker.run_forever(stop, poll_seconds=poll_seconds)
