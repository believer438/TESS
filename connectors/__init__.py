"""Connecteurs TESS — adaptateurs vers systèmes externes.

TESS orchestre les services ; les connecteurs ne les remplacent pas.
Les agents accèdent aux connecteurs via des tools, jamais directement.
"""

from connectors.base import (
    Connector,
    ConnectorResult,
    ConnectorStatus,
    IntegrationMode,
    Provider,
    ProviderRole,
    ResilientConnector,
)
from connectors.registry import ConnectorRegistry, get_connector_registry

__all__ = [
    "Connector",
    "ConnectorResult",
    "ConnectorStatus",
    "IntegrationMode",
    "Provider",
    "ProviderRole",
    "ResilientConnector",
    "ConnectorRegistry",
    "get_connector_registry",
]
