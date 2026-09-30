"""Connecteur domotique — appareils connectés et scénarios maison (MOCK)."""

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

_MOCK_DEVICES = [
    {"device_id": "light_living_01", "name": "Salon — lumière principale", "type": "light", "state": "off"},
    {"device_id": "lock_front_01", "name": "Porte d'entrée", "type": "lock", "state": "locked"},
    {"device_id": "thermo_bedroom_01", "name": "Chambre — thermostat", "type": "thermostat", "state": "22C"},
]


class SmartHomeMockProvider(Provider):
    @property
    def provider_id(self) -> str:
        return "smart_home_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation == "list_devices":
            return ConnectorResult(
                connector_id="smart_home",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={"devices": _MOCK_DEVICES},
            )
        if operation == "get_device_state":
            device_id = params.get("device_id")
            device = next((d for d in _MOCK_DEVICES if d["device_id"] == device_id), None)
            if not device:
                return ConnectorResult(
                    connector_id="smart_home",
                    provider_id=self.provider_id,
                    provider_role=self.role,
                    mode=IntegrationMode.MOCK,
                    status=ConnectorStatus.FAILED,
                    verified=False,
                    operation=operation,
                    error_code="DEVICE_NOT_FOUND",
                )
            return ConnectorResult(
                connector_id="smart_home",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={"device": device},
            )
        if operation == "set_device_state":
            return ConnectorResult(
                connector_id="smart_home",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "device_id": params.get("device_id"),
                    "requested_state": params.get("state"),
                    "applied": True,
                    "confirmation_required": params.get("state") in ("unlock", "open"),
                },
                warning="action simulée — aucun appareil réel commandé",
            )
        if operation == "run_scene":
            return ConnectorResult(
                connector_id="smart_home",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "scene_id": params.get("scene_id"),
                    "status": "EXECUTED_MOCK",
                },
            )
        return ConnectorResult(
            connector_id="smart_home",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.FAILED,
            verified=False,
            operation=operation,
            error_code="UNSUPPORTED_OPERATION",
        )


class SmartHomeConnector(ResilientConnector):
    @property
    def connector_id(self) -> str:
        return "smart_home"

    @property
    def mode(self) -> IntegrationMode:
        return IntegrationMode.MOCK

    @property
    def description(self) -> str:
        return "Domotique et IoT — appareils connectés et scénarios (MOCK)"

    def get_providers(self) -> list[Provider]:
        return [SmartHomeMockProvider()]

    def supported_operations(self) -> list[str]:
        return ["list_devices", "get_device_state", "set_device_state", "run_scene"]
