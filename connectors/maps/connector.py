"""Connecteur cartographique non configuré (aucune donnée géographique simulée)."""

from __future__ import annotations

from connectors.base import (
    ConnectorResult,
    ConnectorStatus,
    IntegrationMode,
    Provider,
    ProviderRole,
    ResilientConnector,
)

class TessLocalMapProvider(Provider):
    """Provider historique désactivé; utiliser CityKnowledgeService pour le graphe."""

    @property
    def provider_id(self) -> str:
        return "tess_local_map"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, _params: dict) -> ConnectorResult:
        return ConnectorResult(
            connector_id="maps",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.UNAVAILABLE,
            verified=False,
            operation=operation,
            data={"status": "NOT_EXECUTED"},
            error_code="MAP_PROVIDER_NOT_CONFIGURED",
        )


class OpenStreetMapFallbackProvider(Provider):
    """Provider OSM réservé à une future intégration réseau configurée."""

    @property
    def provider_id(self) -> str:
        return "openstreetmap"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.FALLBACK

    def execute(self, operation: str, _params: dict) -> ConnectorResult:
        return ConnectorResult(
            connector_id="maps",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.UNAVAILABLE,
            verified=False,
            operation=operation,
            data={"status": "NOT_EXECUTED"},
            error_code="MAP_PROVIDER_NOT_CONFIGURED",
        )


class MapsConnector(ResilientConnector):
    """Cartographie : TESS Local Map (primary) → OpenStreetMap (fallback)."""

    @property
    def connector_id(self) -> str:
        return "maps"

    @property
    def mode(self) -> IntegrationMode:
        return IntegrationMode.MOCK

    @property
    def description(self) -> str:
        return "Cartographie externe — fournisseur à configurer; connaissance locale dans Core"

    def get_providers(self) -> list[Provider]:
        return [TessLocalMapProvider(), OpenStreetMapFallbackProvider()]

    def supported_operations(self) -> list[str]:
        return ["geocode", "reverse_geocode", "search_places", "route"]
