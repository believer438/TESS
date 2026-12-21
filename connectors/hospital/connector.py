"""Connecteur hôpital — aucune donnée ni prise de contact sans provider validé."""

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


class HospitalMockProvider(Provider):
    """Provider de développement qui ne fabrique pas de services hospitaliers."""

    @property
    def provider_id(self) -> str:
        return "hospital_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation not in {"search_hospitals", "get_contact", "request_callback"}:
            return ConnectorResult(
                connector_id="hospital",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.FAILED,
                verified=False,
                operation=operation,
                error_code="UNSUPPORTED_OPERATION",
            )
        return ConnectorResult(
            connector_id="hospital",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.UNAVAILABLE,
            verified=False,
            operation=operation,
            data={"status": "NOT_EXECUTED"},
            error_code="HOSPITAL_PROVIDER_NOT_CONFIGURED",
            warning="Aucun établissement, contact ou rappel n'a été confirmé par un provider.",
        )


class HospitalConnector(ResilientConnector):
    @property
    def connector_id(self) -> str:
        return "hospital"

    @property
    def mode(self) -> IntegrationMode:
        return IntegrationMode.MOCK

    @property
    def description(self) -> str:
        return "Hôpitaux et contacts de santé — indisponibles sans provider vérifié"

    def get_providers(self) -> list[Provider]:
        return [HospitalMockProvider()]

    def supported_operations(self) -> list[str]:
        return ["search_hospitals", "get_contact", "request_callback"]
