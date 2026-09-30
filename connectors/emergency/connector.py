"""Connecteur urgence — services d'urgence locaux Goma (MOCK)."""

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

_EMERGENCY_SERVICES = [
    {"service_id": "fire_goma", "type": "fire", "name": "Pompiers Goma", "priority": "P0"},
    {"service_id": "police_goma", "type": "police", "name": "Police Goma", "priority": "P0"},
    {"service_id": "medical_112", "type": "medical", "name": "Urgences médicales", "priority": "P0"},
]


class EmergencyMockProvider(Provider):
    @property
    def provider_id(self) -> str:
        return "emergency_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation == "list_services":
            incident_type = params.get("incident_type")
            services = _EMERGENCY_SERVICES
            if incident_type:
                services = [s for s in services if s["type"] == incident_type]
            return ConnectorResult(
                connector_id="emergency",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={"services": services, "city": "Goma"},
            )
        if operation == "report_incident":
            return ConnectorResult(
                connector_id="emergency",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "incident_reference": "inc_mock_001",
                    "incident_type": params.get("incident_type"),
                    "location": params.get("location"),
                    "status": "REPORTED_MOCK",
                    "priority": params.get("priority", "P0"),
                },
                warning="incident simulé — aucun service réel contacté en Phase 0",
            )
        if operation == "get_incident_status":
            return ConnectorResult(
                connector_id="emergency",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "incident_reference": params.get("incident_reference"),
                    "status": "ACKNOWLEDGED_MOCK",
                },
            )
        if operation == "dispatch":
            return ConnectorResult(
                connector_id="emergency",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "dispatch_reference": "disp_mock_001",
                    "service_id": params.get("service_id"),
                    "eta_minutes": None,
                    "status": "DISPATCHED_MOCK",
                },
            )
        return ConnectorResult(
            connector_id="emergency",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.FAILED,
            verified=False,
            operation=operation,
            error_code="UNSUPPORTED_OPERATION",
        )


class EmergencyLocalFallbackProvider(Provider):
    """Contacts d'urgence locaux — mode dégradé offline Goma."""

    @property
    def provider_id(self) -> str:
        return "emergency_local_cache"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.FALLBACK

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation in ("list_services", "report_incident"):
            return ConnectorResult(
                connector_id="emergency",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.PARTIAL,
                verified=True,
                operation=operation,
                data={
                    "services": _EMERGENCY_SERVICES,
                    "offline_mode": True,
                    "note": "cache local Goma — synchronisation différée",
                },
            )
        return ConnectorResult(
            connector_id="emergency",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.UNAVAILABLE,
            verified=False,
            operation=operation,
            error_code="OFFLINE_LIMITED",
        )


class EmergencyConnector(ResilientConnector):
    @property
    def connector_id(self) -> str:
        return "emergency"

    @property
    def mode(self) -> IntegrationMode:
        return IntegrationMode.MOCK

    @property
    def description(self) -> str:
        return "Services d'urgence locaux — incendie, police, médical (MOCK)"

    def get_providers(self) -> list[Provider]:
        return [EmergencyMockProvider(), EmergencyLocalFallbackProvider()]

    def supported_operations(self) -> list[str]:
        return ["list_services", "report_incident", "get_incident_status", "dispatch"]
