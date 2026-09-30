"""Connecteur université — établissements d'enseignement Goma (MOCK)."""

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

_GOMA_UNIVERSITIES = [
    {
        "institution_id": "univ_goma",
        "name": "Université de Goma",
        "type": "university",
        "city": "Goma",
        "faculties": ["Droit", "Médecine", "Sciences économiques"],
    },
    {
        "institution_id": "isp_goma",
        "name": "ISP Goma",
        "type": "teacher_training",
        "city": "Goma",
        "faculties": ["Pédagogie"],
    },
]


class UniversityMockProvider(Provider):
    @property
    def provider_id(self) -> str:
        return "university_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation == "search_institutions":
            query = (params.get("query") or "").lower()
            results = [
                u for u in _GOMA_UNIVERSITIES
                if not query or query in u["name"].lower()
            ]
            return ConnectorResult(
                connector_id="university",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={"institutions": results},
            )
        if operation == "get_schedules":
            return ConnectorResult(
                connector_id="university",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.REQUIRES_AUTH,
                verified=False,
                operation=operation,
                error_code="INSTITUTIONAL_AUTH_REQUIRED",
                data={"auth": "institutional_delegation"},
            )
        if operation == "get_contact":
            inst_id = params.get("institution_id")
            match = next((u for u in _GOMA_UNIVERSITIES if u["institution_id"] == inst_id), None)
            if not match:
                return ConnectorResult(
                    connector_id="university",
                    provider_id=self.provider_id,
                    provider_role=self.role,
                    mode=IntegrationMode.MOCK,
                    status=ConnectorStatus.FAILED,
                    verified=False,
                    operation=operation,
                    error_code="INSTITUTION_NOT_FOUND",
                )
            return ConnectorResult(
                connector_id="university",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={"institution": match},
            )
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


class UniversityConnector(ResilientConnector):
    @property
    def connector_id(self) -> str:
        return "university"

    @property
    def mode(self) -> IntegrationMode:
        return IntegrationMode.MOCK

    @property
    def description(self) -> str:
        return "Universités et écoles — délégation institutionnelle (MOCK)"

    def get_providers(self) -> list[Provider]:
        return [UniversityMockProvider()]

    def supported_operations(self) -> list[str]:
        return ["search_institutions", "get_schedules", "get_contact"]
