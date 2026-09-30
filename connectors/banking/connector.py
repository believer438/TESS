"""Connecteur bancaire — MOCK Phase 0, structure prête pour SANDBOX."""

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

_MOCK_SCENARIOS: dict[str, dict[str, Any]] = {
    "read_balance": {
        "account_id": "acct_mock_001",
        "amount_minor": 12345,
        "currency": "USD",
        "external_status": "SUCCESS",
    },
    "read_transactions": {
        "transactions": [
            {"id": "txn_001", "amount_minor": -500, "label": "Retrait MOCK"},
            {"id": "txn_002", "amount_minor": 15000, "label": "Dépôt MOCK"},
        ],
        "external_status": "SUCCESS",
    },
    "payment_status": {
        "payment_reference": "pay_mock_001",
        "status": "WAITING_APPROVAL",
        "external_status": "WAITING_APPROVAL",
    },
}


class MockBankingProvider(Provider):
    """Fournisseur MOCK — scénarios déterministes (mocks/banking/scenarios.json)."""

    @property
    def provider_id(self) -> str:
        return "banking_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        scenario = _MOCK_SCENARIOS.get(operation)
        if scenario is None:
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
            status=ConnectorStatus.SUCCESS,
            verified=True,
            operation=operation,
            data=dict(scenario),
            warning="synthetic fixture; no bank action has been executed",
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
    """Banque : MOCK (primary) → SANDBOX (secondary, structure prête)."""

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
