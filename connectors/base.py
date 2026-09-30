"""Interface de base des connecteurs TESS.

Chaque connecteur expose une chaîne primary → secondary → fallback
pour la résilience (spec : attached_assets, section résilience).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class IntegrationMode(str, Enum):
    """Mode d'exécution explicite — Phase 0 = MOCK uniquement."""

    MOCK = "MOCK"
    SANDBOX = "SANDBOX"
    PRODUCTION = "PRODUCTION"


class ProviderRole(str, Enum):
    PRIMARY = "primary"
    SECONDARY = "secondary"
    FALLBACK = "fallback"


class ConnectorStatus(str, Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    PARTIAL = "PARTIAL"
    UNAVAILABLE = "UNAVAILABLE"
    REQUIRES_AUTH = "REQUIRES_AUTH"
    TIMEOUT = "TIMEOUT"


@dataclass(frozen=True)
class ConnectorResult:
    """Résultat normalisé d'un appel connecteur."""

    connector_id: str
    provider_id: str
    provider_role: ProviderRole
    mode: IntegrationMode
    status: ConnectorStatus
    verified: bool
    operation: str
    data: dict[str, Any] = field(default_factory=dict)
    error_code: str | None = None
    observed_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    warning: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "connector_id": self.connector_id,
            "provider_id": self.provider_id,
            "provider_role": self.provider_role.value,
            "mode": self.mode.value,
            "status": self.status.value,
            "verified": self.verified,
            "operation": self.operation,
            "data": self.data,
            "error_code": self.error_code,
            "observed_at": self.observed_at,
            "warning": self.warning,
        }


class Provider(ABC):
    """Fournisseur individuel au sein d'un connecteur."""

    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Identifiant stable du fournisseur."""

    @property
    @abstractmethod
    def role(self) -> ProviderRole:
        """Rôle dans la chaîne de résilience."""

    @property
    def available(self) -> bool:
        """Indique si le fournisseur est joignable (stub : toujours True en MOCK)."""
        return True

    @abstractmethod
    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        """Exécute une opération sur ce fournisseur."""


class Connector(ABC):
    """Contrat minimal d'un connecteur TESS."""

    @property
    @abstractmethod
    def connector_id(self) -> str:
        """Identifiant aligné sur connectors/registry.json."""

    @property
    @abstractmethod
    def mode(self) -> IntegrationMode:
        """Mode courant (MOCK / SANDBOX / PRODUCTION)."""

    @property
    @abstractmethod
    def description(self) -> str:
        """Description lisible pour l'UI et l'audit."""

    @abstractmethod
    def get_providers(self) -> list[Provider]:
        """Retourne les fournisseurs ordonnés par rôle."""

    def supported_operations(self) -> list[str]:
        """Opérations supportées (surchargeable par connecteur)."""
        return []


class ResilientConnector(Connector):
    """Connecteur avec bascule primary → secondary → fallback."""

    def execute(self, operation: str, params: dict[str, Any] | None = None) -> ConnectorResult:
        params = params or {}
        providers = sorted(
            self.get_providers(),
            key=lambda p: (p.role != ProviderRole.PRIMARY, p.role != ProviderRole.SECONDARY),
        )
        last_error: ConnectorResult | None = None

        for provider in providers:
            if not provider.available:
                continue
            try:
                result = provider.execute(operation, params)
                if result.status == ConnectorStatus.SUCCESS:
                    return result
                last_error = result
            except Exception as exc:  # noqa: BLE001 — frontière connecteur
                last_error = ConnectorResult(
                    connector_id=self.connector_id,
                    provider_id=provider.provider_id,
                    provider_role=provider.role,
                    mode=self.mode,
                    status=ConnectorStatus.FAILED,
                    verified=False,
                    operation=operation,
                    error_code="PROVIDER_EXCEPTION",
                    data={"message": str(exc)},
                )

        if last_error is not None:
            return last_error

        return ConnectorResult(
            connector_id=self.connector_id,
            provider_id="none",
            provider_role=ProviderRole.FALLBACK,
            mode=self.mode,
            status=ConnectorStatus.UNAVAILABLE,
            verified=False,
            operation=operation,
            error_code="NO_PROVIDER_AVAILABLE",
        )
