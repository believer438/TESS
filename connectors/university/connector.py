"""Connecteur universitaire — données indisponibles sans provider institutionnel."""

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


class UniversityMockProvider(Provider):
    """Provider de développement qui ne fabrique pas de données d'étudiants."""

    @property
    def provider_id(self) -> str:
        return "university_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation not in {"search_institutions", "get_schedules", "get_contact"}:
            return ConnectorResult(
                connector_id="university",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.FAILED,
                verified=False,
                operation=operation,
                error_code="UNSUPPORTED_OPERATION",
            )
        return ConnectorResult(
            connector_id="university",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.UNAVAILABLE,
            verified=False,
            operation=operation,
            data={"status": "NOT_EXECUTED"},
            error_code="UNIVERSITY_PROVIDER_NOT_CONFIGURED",
            warning="Aucune donnée institutionnelle ou étudiante n'a été confirmée par un provider.",
        )


class UniversityConnector(ResilientConnector):
    @property
    def connector_id(self) -> str:
        return "university"

    @property
    def mode(self) -> IntegrationMode:
        return IntegrationMode.MOCK

    @property
    def description(self) -> str:
        return "Institutions, contacts et horaires — indisponibles sans provider vérifié"

    def get_providers(self) -> list[Provider]:
        return [UniversityMockProvider()]

    def supported_operations(self) -> list[str]:
        return ["search_institutions", "get_schedules", "get_contact"]
