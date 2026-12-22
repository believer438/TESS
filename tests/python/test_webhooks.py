"""Tests unitaires des garde-fous webhook."""

import hashlib
import hmac
from concurrent.futures import ThreadPoolExecutor

import pytest

from core.security.webhooks import WebhookReplayGuard, WebhookVerificationError, verify_webhook_signature


def _signature(body: bytes, timestamp: str, secret: str) -> str:
    digest = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return f"v1={digest}"


def test_webhook_signature_and_replay_guard() -> None:
    body = b'{"event":"order.updated"}'
    timestamp = "1700000000"
    verify_webhook_signature(
        body=body,
        event_id="evt_1",
        timestamp=timestamp,
        signature=_signature(body, timestamp, "secret"),
        secret="secret",
        now=1700000000,
    )
    guard = WebhookReplayGuard(ttl_seconds=10)
    assert guard.seen_or_mark("evt_1", now=100) is False
    assert guard.seen_or_mark("evt_1", now=101) is True
    assert guard.seen_or_mark("evt_1", now=111) is False


def test_webhook_replay_guard_claim_is_atomic_for_concurrent_dispatches() -> None:
    guard = WebhookReplayGuard(max_entries=10)
    with ThreadPoolExecutor(max_workers=8) as executor:
        claims = list(executor.map(lambda _: guard.claim("evt_race"), range(32)))

    assert claims.count("claimed") == 1
    assert claims.count("processing") == 31
    guard.release("evt_race")
    assert guard.claim("evt_race") == "claimed"
    guard.complete("evt_race")
    assert guard.claim("evt_race") == "seen"


@pytest.mark.parametrize(
    "signature,secret,timestamp",
    [("v1=bad", "secret", "1700000000"), ("v1=bad", None, "1700000000"), ("v1=bad", "secret", "1")],
)
def test_webhook_signature_fail_closed(signature: str, secret: str | None, timestamp: str) -> None:
    with pytest.raises(WebhookVerificationError):
        verify_webhook_signature(
            body=b"{}",
            event_id="evt_2",
            timestamp=timestamp,
            signature=signature,
            secret=secret,
            now=1700000000,
        )
