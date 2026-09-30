import pytest

from core.events.bus import create_event_envelope
from workers.outbox.runner import HttpEventDispatcher, event_signature


def test_event_signature_is_deterministic_and_secret_bound() -> None:
    body = b'{"event_id":"evt_1"}'
    first = event_signature(body, "secret-a")
    assert first == event_signature(body, "secret-a")
    assert first != event_signature(body, "secret-b")
    assert first.startswith("v1=")


def test_http_dispatcher_requires_explicit_destination_and_secret() -> None:
    with pytest.raises(ValueError, match="DISPATCH_URL"):
        HttpEventDispatcher("", "secret")
    with pytest.raises(ValueError, match="DISPATCH_SECRET"):
        HttpEventDispatcher("http://localhost/events", "")


@pytest.mark.asyncio
async def test_http_dispatcher_uses_signed_request() -> None:
    captured = {}

    def transport(request):
        captured["url"] = request.full_url
        captured["signature"] = request.headers["X-tess-event-signature"]
        captured["body"] = request.data
        return 202

    dispatcher = HttpEventDispatcher("http://localhost/events", "secret", transport=transport)
    event = create_event_envelope("TASK_CREATED", "test", "corr-1")
    await dispatcher(event)
    assert captured["url"].endswith("/events")
    assert captured["signature"].startswith("v1=")
    assert captured["body"]
