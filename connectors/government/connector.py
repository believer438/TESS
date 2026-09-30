"""Connecteur gouvernement — services institutionnels (MOCK)."""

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

_GOMA_INSTITUTIONS = [
    {
        "institution_id": "mairie_goma",
        "name": "Mairie de Goma",
        "type": "municipal",
        "services": ["état civil", "permis", "information citoyenne"],
    },
    {
        "institution_id": "gov_nord_kivu",
        "name": "Gouvernorat Nord-Kivu",
        "type": "provincial",
        "services": ["administration", "sécurité civile"],
    },
]


class GovernmentMockProvider(Provider):
    @property
    def provider_id(self) -> str:
        return "government_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation == "search_institutions":
            query = (params.get("query") or "").lower()
            results = [
                i for i in _GOMA_INSTITUTIONS
                if not query or query in i["name"].lower()
            ]
            return ConnectorResult(
                connector_id="government",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={"institutions": results, "region": "Nord-Kivu"},
            )
        if operation == "get_service_info":
            inst_id = params.get("institution_id")
            match = next((i for i in _GOMA_INSTITUTIONS if i["institution_id"] == inst_id), None)
            if not match:
                return ConnectorResult(
                    connector_id="government",
                    provider_id=self.provider_id,
                    provider_role=self.role,
                    mode=IntegrationMode.MOCK,
                    status=ConnectorStatus.FAILED,
                    verified=False,
                    operation=operation,
                    error_code="INSTITUTION_NOT_FOUND",
                )
            return ConnectorResult(
                connector_id="government",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={"institution": match},
            )
        if operation == "submit_request":
            return ConnectorResult(
                connector_id="government",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "request_reference": "gov_req_mock_001",
                    "institution_id": params.get("institution_id"),
                    "status": "SUBMITTED_MOCK",
                },
                warning="demande simulée — aucune soumission réelle",
            )
        return ConnectorResult(
            connector_id="government",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.FAILED,
            verified=False,
            operation=operation,
            error_code="UNSUPPORTED_OPERATION",
        )


class GovernmentConnector(ResilientConnector):
    @property
    def connector_id(self) -> str:
        return "government"

    @property
    def mode(self) -> IntegrationMode:
        return IntegrationMode.MOCK

    @property
    def description(self) -> str:
        return "Services gouvernementaux et institutionnels — Goma (MOCK)"

    def get_providers(self) -> list[Provider]:
        return [GovernmentMockProvider()]

    def supported_operations(self) -> list[str]:
        return ["search_institutions", "get_service_info", "submit_request"]
