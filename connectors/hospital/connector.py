"""Connecteur hôpital — établissements de santé Goma (MOCK)."""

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

_GOMA_HOSPITALS = [
    {
        "hospital_id": "hop_goma_gen",
        "name": "Hôpital Général de Goma",
        "city": "Goma",
        "emergency_line": "+243-XXX-MOCK",
        "services": ["urgences", "maternité", "chirurgie"],
    },
    {
        "hospital_id": "hop_heal_africa",
        "name": "Heal Africa Hospital",
        "city": "Goma",
        "emergency_line": "+243-XXX-MOCK",
        "services": ["urgences", "pédiatrie"],
    },
]


class HospitalMockProvider(Provider):
    @property
    def provider_id(self) -> str:
        return "hospital_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation == "search_hospitals":
            query = (params.get("query") or "").lower()
            results = [
                h for h in _GOMA_HOSPITALS
                if not query or query in h["name"].lower()
            ]
            return ConnectorResult(
                connector_id="hospital",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={"hospitals": results, "city": "Goma"},
                warning="données institutionnelles synthétiques",
            )
        if operation == "get_contact":
            hospital_id = params.get("hospital_id")
            match = next((h for h in _GOMA_HOSPITALS if h["hospital_id"] == hospital_id), None)
            if not match:
                return ConnectorResult(
                    connector_id="hospital",
                    provider_id=self.provider_id,
                    provider_role=self.role,
                    mode=IntegrationMode.MOCK,
                    status=ConnectorStatus.FAILED,
                    verified=False,
                    operation=operation,
                    error_code="HOSPITAL_NOT_FOUND",
                )
            return ConnectorResult(
                connector_id="hospital",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={"contact": match},
            )
        if operation == "request_callback":
            return ConnectorResult(
                connector_id="hospital",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "callback_reference": "cb_hospital_mock_001",
                    "status": "QUEUED",
                    "hospital_id": params.get("hospital_id"),
                },
                warning="aucun appel réel effectué",
            )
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


class HospitalConnector(ResilientConnector):
    @property
    def connector_id(self) -> str:
        return "hospital"

    @property
    def mode(self) -> IntegrationMode:
        return IntegrationMode.MOCK

    @property
    def description(self) -> str:
        return "Hôpitaux et services de santé — Goma (MOCK)"

    def get_providers(self) -> list[Provider]:
        return [HospitalMockProvider()]

    def supported_operations(self) -> list[str]:
        return ["search_hospitals", "get_contact", "request_callback"]
