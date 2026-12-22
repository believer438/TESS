"""Vérification HMAC et anti-rejeu pour les webhooks entrants."""

from __future__ import annotations

import hashlib
import hmac
import threading
import time


class WebhookVerificationError(ValueError):
    """Signature, timestamp ou identifiant webhook invalide."""


class WebhookReplayGuard:
    """Registre mémoire borné pour l'idempotence Phase 0."""

    def __init__(self, *, ttl_seconds: int = 900, max_entries: int = 10_000) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self._seen: dict[str, float] = {}
        self._processing: set[str] = set()
        self._lock = threading.Lock()

    def claim(self, event_id: str, now: float | None = None) -> str:
        """Atomically reserve delivery, distinguishing replays and active work."""
        current = now if now is not None else time.time()
        with self._lock:
            self._expire_seen(current)
            if event_id in self._seen:
                return "seen"
            if event_id in self._processing:
                return "processing"
            if len(self._processing) >= self.max_entries:
                return "full"
            self._processing.add(event_id)
            return "claimed"

    def complete(self, event_id: str, now: float | None = None) -> None:
        """Commit a successful delivery to the replay window."""
        current = now if now is not None else time.time()
        with self._lock:
            self._processing.discard(event_id)
            self._expire_seen(current)
            if len(self._seen) >= self.max_entries:
                oldest = min(self._seen, key=self._seen.get)
                self._seen.pop(oldest, None)
            self._seen[event_id] = current + self.ttl_seconds

    def release(self, event_id: str) -> None:
        """Release a failed delivery so the outbox can retry it."""
        with self._lock:
            self._processing.discard(event_id)

    def _expire_seen(self, current: float) -> None:
        expired = [key for key, expires_at in self._seen.items() if expires_at <= current]
        for key in expired:
            self._seen.pop(key, None)

    def seen_or_mark(self, event_id: str, now: float | None = None) -> bool:
        current = now if now is not None else time.time()
        with self._lock:
            self._expire_seen(current)
            if event_id in self._seen:
                return True
            if len(self._seen) >= self.max_entries:
                oldest = min(self._seen, key=self._seen.get)
                self._seen.pop(oldest, None)
            self._seen[event_id] = current + self.ttl_seconds
            return False

    def is_seen(self, event_id: str, now: float | None = None) -> bool:
        """Check completed replays without reserving an event before delivery."""
        current = now if now is not None else time.time()
        with self._lock:
            self._expire_seen(current)
            return event_id in self._seen


def verify_webhook_signature(
    *,
    body: bytes,
    event_id: str,
    timestamp: str,
    signature: str,
    secret: str | None,
    tolerance_seconds: int = 300,
    now: float | None = None,
) -> None:
    """Vérifie `v1=<hex>` sur `timestamp.body`, en refusant les vieux messages."""
    if not secret:
        raise WebhookVerificationError("Webhook signing secret non configuré")
    if not event_id or len(event_id) > 256:
        raise WebhookVerificationError("Webhook id invalide")
    try:
        observed_at = int(timestamp)
    except (TypeError, ValueError) as exc:
        raise WebhookVerificationError("Webhook timestamp invalide") from exc
    current = int(now if now is not None else time.time())
    if abs(current - observed_at) > tolerance_seconds:
        raise WebhookVerificationError("Webhook timestamp expiré")
    if not signature.startswith("v1="):
        raise WebhookVerificationError("Webhook signature invalide")
    expected = hmac.new(
        secret.encode("utf-8"),
        timestamp.encode("ascii") + b"." + body,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(signature[3:], expected):
        raise WebhookVerificationError("Webhook signature invalide")
