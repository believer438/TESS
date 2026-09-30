"""Connecteur messagerie — canaux de communication (MOCK)."""

from __future__ import annotations

from typing import Any

from connectors.base import (
    ConnectorResult,
    ConnectorStatus,
    IntegrationMode,
    Provider,
    ProviderRole,
    ResilientConnector,
)


class MessagingMockProvider(Provider):
    @property
    def provider_id(self) -> str:
        return "messaging_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation == "send_message":
            return ConnectorResult(
                connector_id="messaging",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.PARTIAL,
                verified=False,
                operation=operation,
                data={
                    "message_id": "msg_mock_001",
                    "channel": params.get("channel", "in_app"),
                    "recipient_id": params.get("recipient_id"),
                    "status": "PREPARED_MOCK",
                },
                warning="aucun message externe réellement livré — Phase 0 MOCK",
            )
        if operation == "list_conversations":
            return ConnectorResult(
                connector_id="messaging",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "conversations": [
                        {"conversation_id": "conv_001", "title": "Support TESS", "unread": 0},
                    ],
                },
            )
        if operation == "get_thread":
            return ConnectorResult(
                connector_id="messaging",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "conversation_id": params.get("conversation_id"),
                    "messages": [],
                },
            )
        return ConnectorResult(
            connector_id="messaging",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.FAILED,
            verified=False,
            operation=operation,
            error_code="UNSUPPORTED_OPERATION",
        )


class MessagingConnector(ResilientConnector):
    @property
    def connector_id(self) -> str:
        return "messaging"

    @property
    def mode(self) -> IntegrationMode:
        return IntegrationMode.MOCK

    @property
    def description(self) -> str:
        return "Messagerie multi-canal — in-app, email, chat (MOCK)"

    def get_providers(self) -> list[Provider]:
        return [MessagingMockProvider()]

    def supported_operations(self) -> list[str]:
        return ["send_message", "list_conversations", "get_thread"]
