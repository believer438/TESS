"""Connecteur télécom — aucune livraison simulée comme une action réelle."""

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
    """Provider local fermé tant qu'aucun opérateur n'est configuré."""

    @property
    def provider_id(self) -> str:
        return "telecom_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation not in {"send_sms", "initiate_call", "push_notification"}:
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
        return ConnectorResult(
            connector_id="telecom",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.UNAVAILABLE,
            verified=False,
            operation=operation,
            data={"status": "NOT_EXECUTED"},
            error_code="TELECOM_PROVIDER_NOT_CONFIGURED",
            warning="Aucun SMS, appel ou push n'a été initié.",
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
        return "SMS, appels et notifications push — indisponibles sans opérateur connecté"

    def get_providers(self) -> list[Provider]:
        return [TelecomMockProvider()]

    def supported_operations(self) -> list[str]:
        return ["send_sms", "initiate_call", "push_notification"]
