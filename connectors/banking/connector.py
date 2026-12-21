"""Connecteur bancaire — opérations indisponibles sans provider réel."""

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

_SUPPORTED_OPERATIONS = {
    "read_balance",
    "read_transactions",
    "payment_status",
    "create_payment_request",
}


class MockBankingProvider(Provider):
    """Provider de développement qui ne simule aucune donnée financière."""

    @property
    def provider_id(self) -> str:
        return "banking_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation not in _SUPPORTED_OPERATIONS:
            return ConnectorResult(
                connector_id="banking",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.FAILED,
                verified=False,
                operation=operation,
                error_code="UNSUPPORTED_OPERATION",
            )
        return ConnectorResult(
            connector_id="banking",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.UNAVAILABLE,
            verified=False,
            operation=operation,
            data={"status": "NOT_EXECUTED"},
            error_code="BANKING_PROVIDER_NOT_CONFIGURED",
            warning="Aucun provider bancaire réel ou sandbox n'est configuré.",
        )


class SandboxBankingProvider(Provider):
    """Structure SANDBOX — prête pour fournisseur de test (désactivée Phase 0)."""

    @property
    def provider_id(self) -> str:
        return "banking_sandbox"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.SECONDARY

    @property
    def available(self) -> bool:
        return False  # Phase 0 — SANDBOX non activé

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        return ConnectorResult(
            connector_id="banking",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.SANDBOX,
            status=ConnectorStatus.REQUIRES_AUTH,
            verified=False,
            operation=operation,
            error_code="SANDBOX_NOT_CONFIGURED",
            data={"auth": "delegated_provider_auth"},
        )


class BankingConnector(ResilientConnector):
    """Banque : refus fermé en MOCK, SANDBOX désactivé jusqu'à configuration."""

    @property
    def connector_id(self) -> str:
        return "banking"

    @property
    def mode(self) -> IntegrationMode:
        return IntegrationMode.MOCK

    @property
    def description(self) -> str:
        return "Services bancaires — lecture compte et paiement délégué (MOCK → SANDBOX)"

    def get_providers(self) -> list[Provider]:
        return [MockBankingProvider(), SandboxBankingProvider()]

    def supported_operations(self) -> list[str]:
        return ["read_balance", "read_transactions", "payment_status", "create_payment_request"]
