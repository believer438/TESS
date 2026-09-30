"""Connecteur cartographie — OpenStreetMap fallback + TESS Local Map stub."""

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

# Données stub Goma — première couche locale TESS
_GOMA_STUB = {
    "city": "Goma",
    "country": "RD Congo",
    "center": {"lat": -1.678, "lon": 29.221},
    "quarters": ["Himbi", "Mikeno", "Kahembe", "Katindo", "Les Volcans"],
}


class TessLocalMapProvider(Provider):
    """Carte locale TESS — mémoire géographique de Goma (stub Phase 0)."""

    @property
    def provider_id(self) -> str:
        return "tess_local_map"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation == "geocode":
            query = params.get("query", "")
            return ConnectorResult(
                connector_id="maps",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "query": query,
                    "results": [
                        {
                            "name": query or "Centre-ville Goma",
                            "lat": _GOMA_STUB["center"]["lat"],
                            "lon": _GOMA_STUB["center"]["lon"],
                            "source": "tess_local_map",
                            "confidence": 0.75,
                        }
                    ],
                },
                warning="stub tess_local_map — données synthétiques Goma",
            )
        if operation == "reverse_geocode":
            return ConnectorResult(
                connector_id="maps",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "address": "Goma, Nord-Kivu, RD Congo",
                    "quarter": params.get("quarter_hint", "Katindo"),
                    "source": "tess_local_map",
                },
            )
        if operation == "search_places":
            return ConnectorResult(
                connector_id="maps",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "places": [
                        {
                            "place_id": "goma_stub_001",
                            "name": params.get("query", "Place inconnue"),
                            "city": "Goma",
                            "source": "tess_local_map",
                        }
                    ],
                },
            )
        return ConnectorResult(
            connector_id="maps",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.FAILED,
            verified=False,
            operation=operation,
            error_code="UNSUPPORTED_OPERATION",
        )


class OpenStreetMapFallbackProvider(Provider):
    """Fallback OpenStreetMap — utilisé si la carte locale est indisponible."""

    @property
    def provider_id(self) -> str:
        return "openstreetmap"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.FALLBACK

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation in ("geocode", "reverse_geocode", "search_places"):
            return ConnectorResult(
                connector_id="maps",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "source": "openstreetmap",
                    "note": "fallback OSM — aucun appel réseau en Phase 0",
                    "query": params.get("query"),
                    "lat": params.get("lat", _GOMA_STUB["center"]["lat"]),
                    "lon": params.get("lon", _GOMA_STUB["center"]["lon"]),
                },
                warning="fallback openstreetmap — fixture MOCK, pas d'appel Nominatim",
            )
        return ConnectorResult(
            connector_id="maps",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.FAILED,
            verified=False,
            operation=operation,
            error_code="UNSUPPORTED_OPERATION",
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
        return "Cartographie et géolocalisation — TESS Local Map + OpenStreetMap fallback"

    def get_providers(self) -> list[Provider]:
        return [TessLocalMapProvider(), OpenStreetMapFallbackProvider()]

    def supported_operations(self) -> list[str]:
        return ["geocode", "reverse_geocode", "search_places", "route"]
