"""Registre central des connecteurs TESS."""

from __future__ import annotations

from connectors.base import (
    Connector,
    ConnectorResult,
    ConnectorStatus,
    IntegrationMode,
    ProviderRole,
)
from connectors.banking.connector import BankingConnector
from connectors.ecommerce.connector import EcommerceConnector
from connectors.emergency.connector import EmergencyConnector
from connectors.government.connector import GovernmentConnector
from connectors.hospital.connector import HospitalConnector
from connectors.maps.connector import MapsConnector
from connectors.messaging.connector import MessagingConnector
from connectors.smart_home.connector import SmartHomeConnector
from connectors.telecom.connector import TelecomConnector
from connectors.university.connector import UniversityConnector

_REGISTRY: "ConnectorRegistry | None" = None


class ConnectorRegistry:
    """Enregistre et résout les connecteurs par identifiant."""

    def __init__(self, *, allow_mock: bool = False) -> None:
        self._connectors: dict[str, Connector] = {}
        self._allow_mock = allow_mock

    def register(self, connector: Connector) -> None:
        self._connectors[connector.connector_id] = connector

    def get(self, connector_id: str) -> Connector | None:
        return self._connectors.get(connector_id)

    def list_connectors(self) -> list[Connector]:
        return list(self._connectors.values())

    def execute(
        self,
        connector_id: str,
        operation: str,
        params: dict | None = None,
    ):
        from connectors.base import ResilientConnector

        connector = self.get(connector_id)
        if connector is None:
            raise KeyError(f"Connecteur inconnu : {connector_id}")
        if not isinstance(connector, ResilientConnector):
            raise TypeError(f"Connecteur {connector_id} n'implémente pas execute()")
        if connector.mode == IntegrationMode.MOCK and not self._allow_mock:
            # A fixture connector must never become a production success by
            # accident.  Keep the shape of a normal connector result so the
            # orchestrator can expose UNAVAILABLE and the LLM can explain the
            # real limitation.
            return ConnectorResult(
                connector_id=connector_id,
                provider_id="none",
                provider_role=ProviderRole.FALLBACK,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.UNAVAILABLE,
                verified=False,
                operation=operation,
                error_code="MOCK_CONNECTOR_DISABLED",
                warning="connecteur de démonstration désactivé hors environnement de test",
            )
        return connector.execute(operation, params or {})


def _bootstrap() -> ConnectorRegistry:
    from core.config.settings import get_settings

    settings = get_settings()
    registry = ConnectorRegistry(
        allow_mock=(settings.platform.allow_mock_connectors or settings.is_mock_mode)
    )
    for connector_cls in (
        MapsConnector,
        BankingConnector,
        HospitalConnector,
        UniversityConnector,
        EcommerceConnector,
        TelecomConnector,
        MessagingConnector,
        SmartHomeConnector,
        EmergencyConnector,
        GovernmentConnector,
    ):
        registry.register(connector_cls())
    return registry


def get_connector_registry() -> ConnectorRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = _bootstrap()
    return _REGISTRY
