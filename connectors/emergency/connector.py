"""Connecteur urgence.

The local catalogue is read-only development data.  No emergency provider is
configured in this workspace, so outbound reporting/dispatch is deliberately
rejected instead of being represented as a successful mock call.
"""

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
    {
        "service_id": "fire_goma",
        "type": "fire",
        "name": "Pompiers Goma",
        "priority": "P0",
        "availability": "mock_only",
        "contactable": False,
        "competencies": ["fire_response"],
        "coverage": ["Goma"],
        "channels": [],
        "source": "development_fixture",
        "verified_at": None,
        "verification_status": "unverified",
    },
    {
        "service_id": "police_goma",
        "type": "police",
        "name": "Police Goma",
        "priority": "P0",
        "availability": "mock_only",
        "contactable": False,
        "competencies": ["public_safety"],
        "coverage": ["Goma"],
        "channels": [],
        "source": "development_fixture",
        "verified_at": None,
        "verification_status": "unverified",
    },
    {
        "service_id": "medical_112",
        "type": "medical",
        "name": "Urgences médicales (référence mock, aucun numéro confirmé)",
        "priority": "P0",
        "availability": "mock_only",
        "contactable": False,
        "competencies": ["medical_assistance"],
        "coverage": ["Goma"],
        "channels": [],
        "source": "development_fixture",
        "verified_at": None,
        "verification_status": "unverified",
    },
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
                status=ConnectorStatus.PARTIAL,
                verified=False,
                operation=operation,
                data={"services": services, "city": "Goma"},
                error_code="MOCK_CATALOGUE_ONLY",
                warning="catalogue de développement uniquement; aucun service ni numéro n'est vérifié ou contactable",
            )
        if operation == "report_incident":
            return ConnectorResult(
                connector_id="emergency",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.UNAVAILABLE,
                verified=False,
                operation=operation,
                data={
                    "incident_type": params.get("incident_type"),
                    "location": params.get("location"),
                    "status": "NOT_EXECUTED",
                    "priority": params.get("priority", "P0"),
                },
                error_code="EXTERNAL_PROVIDER_NOT_CONFIGURED",
                warning="aucun service d'urgence réel configuré; aucun contact n'a été effectué",
            )
        if operation == "get_incident_status":
            return ConnectorResult(
                connector_id="emergency",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.UNAVAILABLE,
                verified=False,
                operation=operation,
                data={
                    "incident_reference": params.get("incident_reference"),
                    "status": "UNKNOWN_NOT_EXECUTED",
                },
                error_code="EXTERNAL_PROVIDER_NOT_CONFIGURED",
            )
        if operation == "dispatch":
            return ConnectorResult(
                connector_id="emergency",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.UNAVAILABLE,
                verified=False,
                operation=operation,
                data={
                    "service_id": params.get("service_id"),
                    "eta_minutes": None,
                    "status": "NOT_EXECUTED",
                },
                error_code="EXTERNAL_PROVIDER_NOT_CONFIGURED",
                warning="aucun service d'urgence réel configuré; aucun dispatch n'a été effectué",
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
        if operation == "list_services":
            return ConnectorResult(
                connector_id="emergency",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.PARTIAL,
                verified=False,
                operation=operation,
                data={
                    "services": _EMERGENCY_SERVICES,
                    "offline_mode": True,
                    "note": "cache local Goma — synchronisation différée",
                },
                error_code="MOCK_CATALOGUE_ONLY",
                warning="cache local uniquement; aucun service ni numéro n'est vérifié ou contactable",
            )
        if operation == "report_incident":
            return ConnectorResult(
                connector_id="emergency",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.UNAVAILABLE,
                verified=False,
                operation=operation,
                data={
                    "status": "NOT_EXECUTED",
                    "offline_mode": True,
                },
                error_code="EXTERNAL_PROVIDER_NOT_CONFIGURED",
                warning="cache local uniquement; aucun service réel contacté",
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
