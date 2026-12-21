"""Connecteur de messagerie — aucun inbox ni livraison simulés comme réels."""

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
    """Provider local fermé tant qu'aucun canal de messagerie n'est configuré."""

    @property
    def provider_id(self) -> str:
        return "messaging_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation not in {"send_message", "list_conversations", "get_thread"}:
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
        return ConnectorResult(
            connector_id="messaging",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.UNAVAILABLE,
            verified=False,
            operation=operation,
            data={"status": "NOT_EXECUTED"},
            error_code="MESSAGING_PROVIDER_NOT_CONFIGURED",
            warning="Aucun message n'a été livré et aucune conversation réelle n'a été lue.",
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
        return "Messagerie multi-canal — indisponible sans provider connecté"

    def get_providers(self) -> list[Provider]:
        return [MessagingMockProvider()]

    def supported_operations(self) -> list[str]:
        return ["send_message", "list_conversations", "get_thread"]
