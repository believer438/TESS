"""Connecteur télécom — SMS, appels, notifications (MOCK)."""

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


class TelecomMockProvider(Provider):
    @property
    def provider_id(self) -> str:
        return "telecom_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation == "send_sms":
            return ConnectorResult(
                connector_id="telecom",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.PARTIAL,
                verified=False,
                operation=operation,
                data={
                    "message_id": "sms_mock_001",
                    "to": params.get("to"),
                    "status": "PREPARED_MOCK",
                },
                warning="aucun SMS réel envoyé — Phase 0 MOCK; confirmation/provider requis",
            )
        if operation == "initiate_call":
            return ConnectorResult(
                connector_id="telecom",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.PARTIAL,
                verified=False,
                operation=operation,
                data={
                    "call_id": "call_mock_001",
                    "to": params.get("to"),
                    "status": "PREPARED_MOCK",
                },
                warning="aucun appel réel initié — Phase 0 MOCK",
            )
        if operation == "push_notification":
            return ConnectorResult(
                connector_id="telecom",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.PARTIAL,
                verified=False,
                operation=operation,
                data={
                    "notification_id": "notif_mock_001",
                    "device_id": params.get("device_id"),
                    "status": "PREPARED_MOCK",
                },
                warning="aucune notification réelle envoyée — Phase 0 MOCK",
            )
        return ConnectorResult(
            connector_id="telecom",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.FAILED,
            verified=False,
            operation=operation,
            error_code="UNSUPPORTED_OPERATION",
        )


class TelecomConnector(ResilientConnector):
    @property
    def connector_id(self) -> str:
        return "telecom"

    @property
    def mode(self) -> IntegrationMode:
        return IntegrationMode.MOCK

    @property
    def description(self) -> str:
        return "SMS, appels et notifications push (MOCK)"

    def get_providers(self) -> list[Provider]:
        return [TelecomMockProvider()]

    def supported_operations(self) -> list[str]:
        return ["send_sms", "initiate_call", "push_notification"]
