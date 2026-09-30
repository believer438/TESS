"""Communication multicanal TESS — contrats et ingestion sécurisée."""

from core.communication.channels import (
    ChannelIngressService,
    InboundChannelMessage,
    normalize_channel_payload,
)

__all__ = ["ChannelIngressService", "InboundChannelMessage", "normalize_channel_payload"]
