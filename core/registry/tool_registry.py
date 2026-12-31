"""Registre dynamique des tools — wrappers connecteurs via ConnectService.

Architecture : Agent → Tool → ConnectService → Connector
Les agents n'appellent jamais directement les connecteurs.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, Protocol

from core.integrations.connect import ConnectService, get_connect_service
from core.types.common import RiskLevel, ToolDefinition
from core.security.input_safety import redact_secrets

_CONNECTORS_REGISTRY_PATH = (
    Path(__file__).resolve().parents[2] / "connectors" / "registry.json"
)

# tool_id → (connector_id, operation) — alias ou collision explicite
_TOOL_BINDINGS: dict[str, tuple[str, str]] = {
    "get_balance": ("banking", "read_balance"),
    "search_product": ("ecommerce", "search_products"),
    # Alias public v1 conservé pendant la migration vers BankAgent.
    "check_balance": ("banking", "read_balance"),
    "get_transactions": ("banking", "read_transactions"),
    "search_place": ("maps", "search_places"),
    "send_emergency_alert": ("emergency", "report_incident"),
    "make_call": ("telecom", "initiate_call"),
    "send_notification": ("telecom", "push_notification"),
    "search_university": ("university", "search_institutions"),
    "university_get_contact": ("university", "get_contact"),
    "government_search_institutions": ("government", "search_institutions"),
}

# Opérations partagées entre connecteurs — tool_id préfixé obligatoire
_COLLISION_OPERATIONS = frozenset({"get_contact", "search_institutions"})

# Agents autorisés par connecteur (Phase 0)
_CANONICAL_CONNECTOR_AGENT_IDS: dict[str, list[str]] = {
    "maps": ["city-agent"],
    "banking": ["bank-agent"],
    "hospital": ["city-agent"],
    "university": ["support-agent"],
    "ecommerce": ["market-agent"],
    "telecom": ["support-agent"],
    "messaging": ["support-agent"],
    "smart_home": ["support-agent"],
    "emergency": ["city-agent"],
    "government": ["support-agent"],
}

# Some operations need narrower ownership than their connector-wide allowlist.
_CANONICAL_TOOL_AGENT_IDS: dict[str, list[str]] = {
    "make_call": ["call-agent"],
}

_LEGACY_CONNECTOR_AGENT_IDS: dict[str, list[str]] = {
    "maps": ["location-agent", "mapping-agent", "traffic-agent"],
    "banking": ["banking-agent", "payment-agent"],
    "hospital": ["medical-agent", "emergency-agent"],
    "university": ["university-agent", "school-agent", "academic-agent"],
    "ecommerce": ["bmarket-assistant-agent", "product-search-agent", "order-agent", "marketplace-agent"],
    "telecom": ["call-agent", "notification-agent", "communication-agent"],
    "messaging": ["messaging-agent", "communication-agent"],
    "smart_home": ["home-agent", "device-agent", "iot-agent"],
    "emergency": ["emergency-agent", "fire-agent", "medical-agent"],
    "government": ["legal-agent", "complaint-agent"],
}

_AGENT_ALIASES = {
    "banking-agent": "bank-agent",
    "payment-agent": "bank-agent",
    "emergency-agent": "city-agent",
    "fire-agent": "city-agent",
    "medical-agent": "city-agent",
    "location-agent": "city-agent",
    "mapping-agent": "city-agent",
    "traffic-agent": "city-agent",
    "bmarket-assistant-agent": "market-agent",
    "product-search-agent": "market-agent",
    "order-agent": "market-agent",
}


def _schema_error(value: Any, schema: dict[str, Any], path: str = "$") -> str | None:
    """Valide le sous-ensemble JSON Schema utilisé par les tools TESS."""
    expected = schema.get("type")
    type_ok = {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "boolean": isinstance(value, bool),
        "null": value is None,
    }
    if expected in type_ok and not type_ok[expected]:
        return f"{path}: type attendu {expected}"
    if isinstance(value, str):
        if len(value) < int(schema.get("minLength", 0)):
            return f"{path}: longueur minimale {schema['minLength']}"
        if "maxLength" in schema and len(value) > int(schema["maxLength"]):
            return f"{path}: longueur maximale {schema['maxLength']}"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            return f"{path}: valeur minimale {schema['minimum']}"
        if "maximum" in schema and value > schema["maximum"]:
            return f"{path}: valeur maximale {schema['maximum']}"
    if "enum" in schema and not any(
        _json_schema_values_equal(value, candidate)
        for candidate in schema["enum"]
    ):
        return f"{path}: valeur hors enum autorisé"
    if isinstance(value, dict):
        for name in schema.get("required", []):
            if name not in value or value[name] is None:
                return f"{path}.{name}: champ requis absent"
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            unknown = sorted(set(value) - set(properties))
            if unknown:
                return f"{path}: propriétés inconnues {', '.join(unknown)}"
        for name, child_schema in properties.items():
            if name in value and isinstance(child_schema, dict):
                error = _schema_error(value[name], child_schema, f"{path}.{name}")
                if error:
                    return error
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            error = _schema_error(item, schema["items"], f"{path}[{index}]")
            if error:
                return error
    return None


_SCHEMA_ANNOTATION_KEYS = frozenset(
    {"$comment", "$id", "$schema", "default", "description", "examples", "title"}
)
_SCHEMA_VALIDATION_KEYS = frozenset(
    {
        "additionalProperties", "enum", "items", "maximum", "maxLength",
        "minimum", "minLength", "properties", "required", "type",
    }
)
_SCHEMA_TYPES = frozenset(
    {"array", "boolean", "integer", "null", "number", "object", "string"}
)


def _schema_definition_error(schema: Any, path: str = "$") -> str | None:
    """Refuse les schémas mal formés ou dont les assertions seraient ignorées."""
    if not isinstance(schema, dict):
        return f"{path}: le schéma doit être un objet"
    unsupported = sorted(
        key for key in schema
        if key not in _SCHEMA_ANNOTATION_KEYS and key not in _SCHEMA_VALIDATION_KEYS
    )
    if unsupported:
        return f"{path}: mots-clés non pris en charge: {', '.join(unsupported)}"

    schema_type = schema.get("type")
    if schema_type is not None and (
        not isinstance(schema_type, str) or schema_type not in _SCHEMA_TYPES
    ):
        return f"{path}.type: type JSON non pris en charge"
    if "enum" in schema and (
        not isinstance(schema["enum"], list) or not schema["enum"]
    ):
        return f"{path}.enum: une liste non vide est requise"
    if "required" in schema and (
        not isinstance(schema["required"], list)
        or any(not isinstance(name, str) for name in schema["required"])
    ):
        return f"{path}.required: une liste de noms est requise"
    if "additionalProperties" in schema and not isinstance(
        schema["additionalProperties"], bool
    ):
        return f"{path}.additionalProperties: seule une valeur booléenne est prise en charge"

    for key in ("minLength", "maxLength"):
        if key in schema and (
            isinstance(schema[key], bool)
            or not isinstance(schema[key], int)
            or schema[key] < 0
        ):
            return f"{path}.{key}: un entier positif ou nul est requis"
    for key in ("minimum", "maximum"):
        if key in schema and (
            isinstance(schema[key], bool)
            or not isinstance(schema[key], (int, float))
            or not math.isfinite(schema[key])
        ):
            return f"{path}.{key}: une borne numérique finie est requise"
    if (
        "minLength" in schema
        and "maxLength" in schema
        and schema["minLength"] > schema["maxLength"]
    ):
        return f"{path}: minLength ne peut pas dépasser maxLength"
    if (
        "minimum" in schema
        and "maximum" in schema
        and schema["minimum"] > schema["maximum"]
    ):
        return f"{path}: minimum ne peut pas dépasser maximum"

    properties = schema.get("properties", {})
    if not isinstance(properties, dict) or any(
        not isinstance(name, str) for name in properties
    ):
        return f"{path}.properties: un objet indexé par des noms est requis"
    for name, child in properties.items():
        error = _schema_definition_error(child, f"{path}.properties.{name}")
        if error:
            return error
    if "items" in schema:
        error = _schema_definition_error(schema["items"], f"{path}.items")
        if error:
            return error
    return None


def _json_schema_values_equal(left: Any, right: Any) -> bool:
    """Compare les valeurs JSON sans confondre booléens et nombres Python."""
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is bool and type(right) is bool and left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        return len(left) == len(right) and all(
            _json_schema_values_equal(a, b) for a, b in zip(left, right)
        )
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            _json_schema_values_equal(left[key], right[key]) for key in left
        )
    return left == right

# Permissions et risque par opération (surcharge)
_OPERATION_META: dict[str, dict[str, Any]] = {
    "search_products": {
        "permissions": ["commerce:read"],
        "risk_level": RiskLevel.LOW,
        "confirmation_required": False,
    },
    "get_product": {
        "permissions": ["commerce:read"],
        "risk_level": RiskLevel.LOW,
        "confirmation_required": False,
    },
    "read_balance": {
        "permissions": ["banking:read"],
        "risk_level": RiskLevel.HIGH,
        "confirmation_required": False,
    },
    "read_transactions": {
        "permissions": ["banking:read"],
        "risk_level": RiskLevel.HIGH,
        "confirmation_required": False,
    },
    "payment_status": {
        "permissions": ["banking:read"],
        "risk_level": RiskLevel.CRITICAL,
        "confirmation_required": False,
    },
    "create_payment_request": {
        "permissions": ["payment:request"],
        "risk_level": RiskLevel.CRITICAL,
        "confirmation_required": True,
    },
    "search_hospitals": {
        "permissions": ["location", "health:read"],
        "risk_level": RiskLevel.HIGH,
        "confirmation_required": False,
    },
    "request_callback": {
        "permissions": ["health:contact"],
        "risk_level": RiskLevel.HIGH,
        "confirmation_required": True,
    },
    "search_places": {
        "permissions": ["geo:read", "location"],
        "risk_level": RiskLevel.LOW,
        "confirmation_required": False,
        "required_inputs": ["query"],
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    "route": {
        "permissions": ["geo:read"],
        "risk_level": RiskLevel.MEDIUM,
        "confirmation_required": False,
    },
    "report_incident": {
        "permissions": ["emergency:report"],
        "risk_level": RiskLevel.CRITICAL,
        "confirmation_required": True,
        "required_inputs": ["incident_type", "location"],
        "input_schema": {
            "type": "object",
            "properties": {
                "incident_type": {"type": "string"},
                "location": {"type": "string"},
            },
            "required": ["incident_type", "location"],
            "additionalProperties": False,
        },
    },
    "dispatch": {
        "permissions": ["emergency:dispatch"],
        "risk_level": RiskLevel.CRITICAL,
        "confirmation_required": True,
    },
    "send_sms": {
        "permissions": ["communication:send"],
        "risk_level": RiskLevel.HIGH,
        "confirmation_required": True,
        "required_inputs": ["to", "body"],
        "input_schema": {
            "type": "object",
            "properties": {
                "to": {"type": "string", "minLength": 2, "maxLength": 160},
                "body": {"type": "string", "minLength": 1, "maxLength": 1600},
                "case_id": {"type": "string", "maxLength": 64},
            },
            "required": ["to", "body"],
            "additionalProperties": False,
        },
    },
    "initiate_call": {
        "permissions": ["communication:call"],
        "risk_level": RiskLevel.HIGH,
        "confirmation_required": True,
        "required_inputs": ["destination", "purpose"],
        "input_schema": {
            "type": "object",
            "properties": {
                "destination": {"type": "string", "minLength": 2, "maxLength": 160},
                "purpose": {"type": "string", "minLength": 1, "maxLength": 500},
                "case_id": {"type": "string", "maxLength": 64},
            },
            "required": ["destination", "purpose"],
            "additionalProperties": False,
        },
    },
    "push_notification": {
        "permissions": ["communication:notify"],
        "risk_level": RiskLevel.MEDIUM,
        "confirmation_required": False,
        "required_inputs": ["title", "body"],
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "minLength": 1, "maxLength": 200},
                "body": {"type": "string", "minLength": 1, "maxLength": 2000},
            },
            "required": ["title", "body"],
            "additionalProperties": False,
        },
    },
    "set_device_state": {
        "permissions": ["home:control"],
        "risk_level": RiskLevel.MEDIUM,
        "confirmation_required": True,
    },
    "run_scene": {
        "permissions": ["home:control"],
        "risk_level": RiskLevel.MEDIUM,
        "confirmation_required": True,
    },
    "add_to_cart": {
        "permissions": ["commerce:cart"],
        "risk_level": RiskLevel.HIGH,
        "confirmation_required": True,
    },
    "prepare_order": {
        "permissions": ["commerce:order"],
        "risk_level": RiskLevel.HIGH,
        "confirmation_required": True,
    },
    "manual_payment_options": {
        "permissions": ["payments:read"],
        "risk_level": RiskLevel.LOW,
        "confirmation_required": False,
    },
    "get_manual_payment": {
        "permissions": ["payments:read"],
        "risk_level": RiskLevel.LOW,
        "confirmation_required": False,
    },
    "submit_request": {
        "permissions": ["government:submit"],
        "risk_level": RiskLevel.HIGH,
        "confirmation_required": True,
    },
}


@dataclass(frozen=True)
class ConnectorToolBinding:
    """Liaison tool → connecteur (via TESS Connect)."""

    connector_id: str
    operation: str


@dataclass
class RegisteredTool:
    definition: ToolDefinition
    binding: ConnectorToolBinding | None = None
    handler: Callable[
        [str, dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]] | dict[str, Any]
    ] | None = None


class ToolRegistry(Protocol):
    def register(
        self,
        tool: ToolDefinition,
        binding: ConnectorToolBinding | None = None,
        *,
        handler: Callable[
            [str, dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]] | dict[str, Any]
        ] | None = None,
    ) -> None: ...
    def unregister(self, tool_id: str) -> bool: ...
    def get(self, tool_id: str) -> ToolDefinition | None: ...
    def get_binding(self, tool_id: str) -> ConnectorToolBinding | None: ...
    def list(self) -> list[ToolDefinition]: ...
    def list_for_agent(self, agent_id: str) -> list[ToolDefinition]: ...
    def list_local_tools(self) -> list[RegisteredTool]: ...
    def execute(
        self,
        tool_id: str,
        user_id: str,
        params: dict[str, Any] | None = None,
        *,
        connect_service: ConnectService | None = None,
        agent_id: str | None = None,
        permissions: list[str] | None = None,
        confirmed: bool = False,
        confirmation_claimed: bool = False,
    ) -> dict[str, Any]: ...

    async def execute_async(
        self,
        tool_id: str,
        user_id: str,
        params: dict[str, Any] | None = None,
        *,
        agent_id: str | None = None,
        permissions: list[str] | None = None,
        confirmed: bool = False,
        confirmation_claimed: bool = False,
        execution_context: dict[str, Any] | None = None,
        connect_service: ConnectService | None = None,
    ) -> dict[str, Any]: ...


class InMemoryToolRegistry:
    """Registre in-memory — définitions + exécution via ConnectService."""

    def __init__(self, event_bus: Any | None = None) -> None:
        self._tools: dict[str, RegisteredTool] = {}
        self.event_bus = event_bus
        self._confirmation_consumer: Callable[..., Awaitable[bool]] | None = None

    def set_event_bus(self, event_bus: Any | None) -> None:
        """Branche le bus partagé utilisé pour tracer les appels de tools."""
        self.event_bus = event_bus

    def set_confirmation_consumer(
        self, consumer: Callable[..., Awaitable[bool]] | None
    ) -> None:
        """Injecte le service Core qui consomme les bindings d'approbation."""
        self._confirmation_consumer = consumer

    async def consume_confirmation(
        self,
        *,
        case_id: str,
        user_id: str,
        session_id: str,
        operation_hash: str,
    ) -> bool:
        consumer = self._confirmation_consumer
        if consumer is None:
            return False
        try:
            return bool(await consumer(
                case_id=case_id,
                user_id=user_id,
                session_id=session_id,
                operation_hash=operation_hash,
            ))
        except Exception:
            # Confirmation storage is an authorization dependency. A database
            # fault must fail closed and never turn a pending action into an
            # execution.
            return False

    def register(
        self,
        tool: ToolDefinition,
        binding: ConnectorToolBinding | None = None,
        *,
        handler: Callable[
            [str, dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]] | dict[str, Any]
        ] | None = None,
    ) -> None:
        tool_id = tool.tool_id
        if tool_id in self._tools:
            raise ValueError(f"Tool already registered: {tool_id}")
        if binding is not None and handler is not None:
            raise ValueError("Un tool ne peut pas avoir simultanément un connecteur et un handler")
        for schema_name, schema in (
            ("input_schema", tool.input_schema),
            ("output_schema", tool.output_schema),
        ):
            schema_error = _schema_definition_error(schema)
            if schema_error:
                raise ValueError(
                    f"Schéma {schema_name} invalide pour {tool_id}: {schema_error}"
                )
        self._tools[tool_id] = RegisteredTool(
            definition=tool, binding=binding, handler=handler
        )

    def unregister(self, tool_id: str) -> bool:
        return self._tools.pop(tool_id, None) is not None

    def bind_handler(
        self,
        tool_id: str,
        handler: Callable[
            [str, dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]] | dict[str, Any]
        ],
    ) -> None:
        """Bind a runtime adapter while retaining the tool's connector metadata."""
        registered = self._tools.get(tool_id)
        if registered is None:
            raise KeyError(f"Tool inconnu : {tool_id}")
        registered.handler = handler

    def get(self, tool_id: str) -> ToolDefinition | None:
        registered = self._tools.get(tool_id)
        return registered.definition if registered else None

    def get_binding(self, tool_id: str) -> ConnectorToolBinding | None:
        registered = self._tools.get(tool_id)
        return registered.binding if registered else None

    def list(self) -> list[ToolDefinition]:
        return [entry.definition for entry in self._tools.values()]

    def list_for_agent(self, agent_id: str) -> list[ToolDefinition]:
        return [
            entry.definition
            for entry in self._tools.values()
            if agent_id in entry.definition.agent_ids
        ]

    def list_connector_tools(self) -> list[RegisteredTool]:
        return [entry for entry in self._tools.values() if entry.binding is not None]

    def list_local_tools(self) -> list[RegisteredTool]:
        return [entry for entry in self._tools.values() if entry.handler is not None]

    def _validate_call(
        self,
        tool_id: str,
        params: dict[str, Any] | None,
        *,
        agent_id: str | None,
        permissions: list[str] | None,
        confirmed: bool,
        confirmation_claimed: bool = False,
    ) -> tuple[RegisteredTool, dict[str, Any]]:
        registered = self._tools.get(tool_id)
        if registered is None:
            raise KeyError(f"Tool inconnu : {tool_id}")
        definition = registered.definition
        effective_agent_id = _AGENT_ALIASES.get(agent_id, agent_id)
        if (
            effective_agent_id is not None
            and agent_id not in definition.agent_ids
            and effective_agent_id not in definition.agent_ids
        ):
            raise PermissionError(f"Agent non autorisé pour l'outil {tool_id}")
        if permissions is None:
            raise PermissionError(f"Permissions explicites requises pour l'outil {tool_id}")
        granted = set(permissions)
        if "*" not in granted and not all(
            permission in granted
            or f"{permission.split(':')[0]}:*" in granted
            or "admin:*" in granted
            for permission in definition.permissions
        ):
            raise PermissionError(f"Permissions insuffisantes pour l'outil {tool_id}")
        if definition.confirmation_required and not (confirmed and confirmation_claimed):
            raise PermissionError(f"Confirmation explicite requise pour l'outil {tool_id}")

        validated_params = params or {}
        required = set(definition.required_inputs)
        required.update(definition.input_schema.get("required", []))
        missing = sorted(
            name for name in required
            if name not in validated_params or validated_params[name] in (None, "")
        )
        if missing:
            raise ValueError(
                f"Paramètres requis manquants pour {tool_id}: {', '.join(missing)}"
            )
        properties = definition.input_schema.get("properties", {})
        if definition.input_schema.get("additionalProperties") is False:
            unknown = sorted(set(validated_params) - set(properties))
            if unknown:
                raise ValueError(f"Paramètres inconnus pour {tool_id}: {', '.join(unknown)}")
        schema_error = _schema_error(validated_params, definition.input_schema)
        if schema_error:
            raise ValueError(f"Paramètres invalides pour {tool_id}: {schema_error}")
        return registered, validated_params

    @staticmethod
    def _validate_output(registered: RegisteredTool, payload: dict[str, Any]) -> dict[str, Any]:
        output_schema = registered.definition.output_schema or {}
        if output_schema:
            if "data" not in payload:
                raise ValueError(
                    f"Résultat invalide pour {registered.definition.tool_id}: $.data absent"
                )
            schema_error = _schema_error(payload["data"], output_schema, "$.data")
            if schema_error:
                raise ValueError(
                    f"Résultat invalide pour {registered.definition.tool_id}: {schema_error}"
                )
        return redact_secrets(payload)  # type: ignore[return-value]

    def execute(
        self,
        tool_id: str,
        user_id: str,
        params: dict[str, Any] | None = None,
        *,
        connect_service: ConnectService | None = None,
        agent_id: str | None = None,
        permissions: list[str] | None = None,
        confirmed: bool = False,
        confirmation_claimed: bool = False,
    ) -> dict[str, Any]:
        registered, params = self._validate_call(
            tool_id,
            params,
            agent_id=agent_id,
            permissions=permissions,
            confirmed=confirmed,
            confirmation_claimed=confirmation_claimed,
        )
        if registered.binding is None:
            raise ValueError(f"Tool {tool_id} n'a pas d'exécuteur synchrone")

        service = connect_service or get_connect_service()
        result = service.execute_via_connector(
            user_id,
            registered.binding.connector_id,
            registered.binding.operation,
            params,
        )
        payload = result.to_dict()
        return self._validate_output(registered, payload)

    async def execute_async(
        self,
        tool_id: str,
        user_id: str,
        params: dict[str, Any] | None = None,
        *,
        agent_id: str | None = None,
        permissions: list[str] | None = None,
        confirmed: bool = False,
        confirmation_claimed: bool = False,
        execution_context: dict[str, Any] | None = None,
        connect_service: ConnectService | None = None,
    ) -> dict[str, Any]:
        registered, validated_params = self._validate_call(
            tool_id,
            params,
            agent_id=agent_id,
            permissions=permissions,
            confirmed=confirmed,
            confirmation_claimed=confirmation_claimed,
        )
        context = execution_context or {}
        correlation_id = str(context.get("correlation_id") or "corr_unknown")
        event_context = {
            "tool_id": tool_id,
            "agent_id": agent_id,
            "mission_id": context.get("mission_id"),
            "task_id": context.get("task_id"),
        }
        await self._publish_tool_event(
            "TOOL_EXECUTION_STARTED", correlation_id, event_context
        )
        try:
            if registered.handler is None:
                payload = await asyncio.to_thread(
                    self.execute,
                    tool_id,
                    user_id,
                    validated_params,
                    connect_service=connect_service,
                    agent_id=agent_id,
                    permissions=permissions,
                    confirmed=confirmed,
                    confirmation_claimed=confirmation_claimed,
                )
            else:
                result = registered.handler(user_id, validated_params, context)
                raw_payload = await result if inspect.isawaitable(result) else result
                if not isinstance(raw_payload, dict):
                    raise ValueError(f"Résultat invalide pour {tool_id}: objet attendu")
                payload = self._validate_output(registered, raw_payload)
        except Exception as exc:
            await self._publish_tool_event(
                "TOOL_EXECUTION_FINISHED",
                correlation_id,
                {
                    **event_context,
                    "tool_status": (
                        "REJECTED"
                        if isinstance(exc, (KeyError, PermissionError, ValueError))
                        else "ERROR"
                    ),
                    "verified": False,
                    "error_code": type(exc).__name__,
                },
            )
            raise
        verified = (
            str(payload.get("status", "")).upper() == "SUCCESS"
            and payload.get("verified") is True
            and str(payload.get("mode", "")).upper() not in {"MOCK", "SIMULATED"}
        )
        await self._publish_tool_event(
            "TOOL_EXECUTION_FINISHED",
            correlation_id,
            {
                **event_context,
                "tool_status": str(payload.get("status") or "UNKNOWN").upper()[:64],
                "verified": verified,
            },
        )
        return payload

    async def _publish_tool_event(
        self, event_type: str, correlation_id: str, payload: dict[str, Any]
    ) -> None:
        if self.event_bus is None:
            return
        from core.events.bus import create_event_envelope

        await self.event_bus.publish(
            create_event_envelope(event_type, "tool_registry", correlation_id, payload),
            persist=False,
        )

    def register_if_absent(
        self,
        tool: ToolDefinition,
        binding: ConnectorToolBinding | None = None,
        *,
        handler: Callable[
            [str, dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]] | dict[str, Any]
        ] | None = None,
    ) -> None:
        if self.get(tool.tool_id) is None:
            self.register(tool, binding, handler=handler)


def _load_connectors_manifest() -> dict[str, list[str]]:
    if not _CONNECTORS_REGISTRY_PATH.exists():
        return {}
    data = json.loads(_CONNECTORS_REGISTRY_PATH.read_text(encoding="utf-8"))
    manifest: dict[str, list[str]] = {}
    for connector in data.get("connectors", []):
        manifest[connector["id"]] = list(connector.get("operations", []))
    return manifest


def _tool_id_for(connector_id: str, operation: str) -> str:
    for tool_id, (cid, op) in _TOOL_BINDINGS.items():
        if cid == connector_id and op == operation:
            return tool_id
    if operation in _COLLISION_OPERATIONS:
        if connector_id == "hospital" and operation == "get_contact":
            return "get_contact"
        return f"{connector_id}_{operation}"
    return operation


def _human_name(tool_id: str, operation: str) -> str:
    return tool_id.replace("_", " ").title()


def _build_tool_definition(
    tool_id: str,
    connector_id: str,
    operation: str,
    *,
    agent_ids: list[str] | None = None,
) -> ToolDefinition:
    meta = _OPERATION_META.get(operation, {})
    agent_ids = agent_ids if agent_ids is not None else _CANONICAL_CONNECTOR_AGENT_IDS.get(connector_id, [])
    return ToolDefinition(
        tool_id=tool_id,
        name=_human_name(tool_id, operation),
        description=(
            f"Exécute {operation} via connecteur {connector_id} "
            f"(TESS Connect — Phase 0 MOCK)"
        ),
        agent_ids=agent_ids,
        permissions=meta.get("permissions", [f"{connector_id}:read"]),
        risk_level=meta.get("risk_level", RiskLevel.LOW),
        confirmation_required=meta.get("confirmation_required", False),
        input_schema=meta.get(
            "input_schema",
            {"type": "object", "additionalProperties": True},
        ),
        output_schema={"type": "object", "additionalProperties": True},
        required_inputs=list(meta.get("required_inputs", [])),
    )


def _expected_bindings_from_manifest() -> dict[str, ConnectorToolBinding]:
    manifest = _load_connectors_manifest()
    bindings: dict[str, ConnectorToolBinding] = {}

    for connector_id, operations in manifest.items():
        for operation in operations:
            tool_id = _tool_id_for(connector_id, operation)
            bindings[tool_id] = ConnectorToolBinding(
                connector_id=connector_id,
                operation=operation,
            )

    for tool_id, (connector_id, operation) in _TOOL_BINDINGS.items():
        bindings[tool_id] = ConnectorToolBinding(
            connector_id=connector_id,
            operation=operation,
        )

    return bindings


def validate_connector_tool_coverage(
    registry: InMemoryToolRegistry | None = None,
) -> list[str]:
    """Retourne les opérations registry.json sans tool enregistré."""
    reg = registry or get_tool_registry()
    manifest = _load_connectors_manifest()
    missing: list[str] = []

    for connector_id, operations in manifest.items():
        for operation in operations:
            tool_id = _tool_id_for(connector_id, operation)
            if reg.get(tool_id) is None:
                missing.append(f"{connector_id}.{operation} → {tool_id}")

    return missing


def register_connector_tools(
    registry: InMemoryToolRegistry,
    *,
    canonical: bool = True,
) -> int:
    """Enregistre les tools wrapper des connecteurs (idempotent)."""
    bindings = _expected_bindings_from_manifest()
    registered = 0

    for tool_id, binding in sorted(bindings.items()):
        if registry.get(tool_id) is not None:
            continue
        agent_ids = _CANONICAL_TOOL_AGENT_IDS.get(tool_id)
        if agent_ids is None:
            agents = (
                _CANONICAL_CONNECTOR_AGENT_IDS
                if canonical
                else _LEGACY_CONNECTOR_AGENT_IDS
            )
            agent_ids = agents.get(binding.connector_id, [])
        tool = _build_tool_definition(
            tool_id,
            binding.connector_id,
            binding.operation,
            agent_ids=agent_ids,
        )
        registry.register(tool, binding)
        registered += 1

    return registered


def _bootstrap_default_tools(registry: InMemoryToolRegistry) -> None:
    register_connector_tools(registry)


_TOOL_REGISTRY: InMemoryToolRegistry | None = None


def get_tool_registry() -> InMemoryToolRegistry:
    global _TOOL_REGISTRY
    if _TOOL_REGISTRY is None:
        _TOOL_REGISTRY = InMemoryToolRegistry()
        _bootstrap_default_tools(_TOOL_REGISTRY)
    return _TOOL_REGISTRY


# 15 tools agents/index.py → connecteurs (Agent → Tool → Connector)
_DOMAIN_TOOL_BINDINGS: dict[str, tuple[str, str]] = {
    "get_traffic_status": ("maps", "route"),
    "geocode": ("maps", "geocode"),
    "search_product": ("ecommerce", "search_products"),
    "analyze_query": ("ecommerce", "analyze_query"),
    "get_recommendations": ("ecommerce", "get_recommendations"),
    "get_product": ("ecommerce", "get_product"),
    "get_product_offers": ("ecommerce", "get_product_offers"),
    "get_buy_box": ("ecommerce", "get_buy_box"),
    "list_categories": ("ecommerce", "list_categories"),
    "list_brands": ("ecommerce", "list_brands"),
    "get_cart": ("ecommerce", "get_cart"),
    "preview_price": ("ecommerce", "preview_price"),
    "validate_coupon": ("ecommerce", "validate_coupon"),
    "get_product_rating": ("ecommerce", "get_product_rating"),
    "get_product_reviews": ("ecommerce", "get_product_reviews"),
    "prepare_order": ("ecommerce", "prepare_order"),
    "check_balance": ("banking", "read_balance"),
    "create_payment_request": ("banking", "create_payment_request"),
    "control_device": ("smart_home", "set_device_state"),
    "device_registry_lookup": ("smart_home", "get_device_state"),
    "legal_guidance": ("government", "get_service_info"),
    "report_abuse": ("government", "submit_request"),
    "make_call": ("telecom", "initiate_call"),
    "send_sms": ("telecom", "send_sms"),
    "push_notification": ("telecom", "push_notification"),
}

# Actions workflow YAML → tool_id (si différent du nom d'action)
WORKFLOW_ACTION_TOOL_ALIASES: dict[str, str] = {
    "suggest_route": "get_traffic_status",
    "search_products": "search_product",
    "transfer_funds": "create_payment_request",
    "report_abuse": "report_abuse",
    "geocode": "geocode",
    "control_device": "control_device",
    "check_balance": "check_balance",
    "get_traffic_status": "get_traffic_status",
    "make_call": "make_call",
    "send_sms": "send_sms",
    "push_notification": "push_notification",
    "prepare_order": "prepare_order",
    "legal_guidance": "legal_guidance",
    "device_registry_lookup": "device_registry_lookup",
}


def _domain_tool_to_core(tool) -> ToolDefinition:
    """Convertit agents.index.ToolDefinition → core.types.ToolDefinition."""
    risk = tool.risk_level
    if isinstance(risk, str):
        risk = RiskLevel(risk)
    agent_ids = list(tool.agent_ids)
    canonical_agents = {
        "search_product": ["market-agent"],
        "get_product": ["market-agent"],
    }
    for agent_id in canonical_agents.get(tool.tool_id, []):
        if agent_id not in agent_ids:
            agent_ids.append(agent_id)
    return ToolDefinition(
        tool_id=tool.tool_id,
        name=tool.name,
        description=tool.description,
        agent_ids=agent_ids,
        permissions=list(tool.permissions),
        risk_level=risk,
        confirmation_required=tool.confirmation_required,
        input_schema=dict(tool.input_schema),
        output_schema=dict(tool.output_schema),
        required_inputs=list(tool.input_schema.get("required", [])),
    )


def register_domain_agent_tools(registry: InMemoryToolRegistry) -> int:
    """Enregistre les 15 DEFAULT_TOOLS avec liaisons connecteur (idempotent)."""
    from agents.index import DEFAULT_TOOLS

    registered = 0
    for domain_tool in DEFAULT_TOOLS:
        binding = None
        connector_binding = _DOMAIN_TOOL_BINDINGS.get(domain_tool.tool_id)
        if connector_binding:
            binding = ConnectorToolBinding(
                connector_id=connector_binding[0],
                operation=connector_binding[1],
            )
        # Domain contracts are more specific than the generic connector
        # manifest (notably commerce:read vs ecommerce:read).  Replace the
        # generic registration when a domain contract exists.
        if registry.get(domain_tool.tool_id) is not None:
            if binding is None:
                continue
            registry.unregister(domain_tool.tool_id)
        registry.register(_domain_tool_to_core(domain_tool), binding)
        registered += 1
    return registered


def register_all_agent_tools(
    registry: InMemoryToolRegistry,
    *,
    include_domain_tools: bool = True,
) -> int:
    """Enregistre les tools des connecteurs et, si demandé, les legacy tools."""
    connector_count = register_connector_tools(
        registry,
        canonical=not include_domain_tools,
    )
    domain_count = register_domain_agent_tools(registry) if include_domain_tools else 0
    return connector_count + domain_count


def resolve_workflow_tool_id(action: str) -> str:
    """Résout une action YAML vers un tool_id enregistré."""
    return WORKFLOW_ACTION_TOOL_ALIASES.get(action, action)
