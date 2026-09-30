import pytest

from core.api.schemas import ChatMessageResponse
from core.communication.channels import ChannelIngressService, normalize_channel_payload
from core.events.bus import AsyncEventBus


def test_normalize_twilio_sms_payload() -> None:
    message = normalize_channel_payload(
        "twilio",
        {"MessageSid": "SM-1", "From": "+243900000000", "Body": "Bonjour TESS"},
    )
    assert message is not None
    assert message.channel == "sms"
    assert message.external_message_id == "SM-1"
    assert message.text == "Bonjour TESS"


def test_normalize_whatsapp_cloud_payload() -> None:
    message = normalize_channel_payload(
        "meta",
        {
            "entry": [{"changes": [{"value": {"messages": [
                {"id": "wamid-1", "from": "243900000000", "text": {"body": "Aide"}}
            ]}}]}]
        },
    )
    assert message is not None
    assert message.channel == "whatsapp"
    assert message.sender == "243900000000"


class FakeOrchestrator:
    def __init__(self) -> None:
        self.calls = 0

    async def process_message(self, text, user, trace):
        self.calls += 1
        return ChatMessageResponse(
            request_id=trace.request_id,
            session_id=user.session_id,
            reply=f"Réponse à : {text}",
        )


class FakeChannelStore:
    def __init__(self) -> None:
        self.keys: set[str] = set()

    async def claim(self, dedupe_key, message) -> bool:
        if dedupe_key in self.keys:
            return False
        self.keys.add(dedupe_key)
        return True


@pytest.mark.asyncio
async def test_channel_ingress_routes_once_and_never_claims_delivery() -> None:
    orchestrator = FakeOrchestrator()
    service = ChannelIngressService(orchestrator, AsyncEventBus(), store=FakeChannelStore())
    message = normalize_channel_payload(
        "twilio",
        {"MessageSid": "SM-2", "From": "+243900000000", "Body": "État de Goma"},
    )
    assert message is not None
    result = await service.ingest(message)
    duplicate = await service.ingest(message)
    assert result["accepted"] is True
    assert result["outbound_delivery"]["status"] == "NOT_SENT"
    assert duplicate["duplicate"] is True
    assert orchestrator.calls == 1
