"""Régressions de sécurité sur le chemin Workflow → Agent → Tool."""

import pytest

from agents.base.registry import InMemoryAgentRegistry
from core.orchestrator.workflow_agent_handler import create_registry_agent_handler
from core.registry.tool_registry import (
    ConnectorToolBinding,
    InMemoryToolRegistry,
    _schema_error,
)
from core.types.common import RiskLevel, ToolDefinition


def _registry(*, confirmation_required: bool = False) -> InMemoryToolRegistry:
    registry = InMemoryToolRegistry()
    registry.register(
        ToolDefinition(
            tool_id="send_sms",
            name="Send SMS",
            description="Phase 0 test tool",
            agent_ids=["communication-agent"],
            permissions=["communication:send"],
            risk_level=RiskLevel.HIGH,
            confirmation_required=confirmation_required,
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        ),
        ConnectorToolBinding(connector_id="telecom", operation="send_sms"),
    )
    return registry


def test_workflow_handler_forwards_user_permissions_to_tool_registry() -> None:
    handler = create_registry_agent_handler(
        InMemoryAgentRegistry(), tool_registry=_registry()
    )

    with pytest.raises(PermissionError, match="Permissions insuffisantes"):
        handler(
            "communication-agent",
            "send_sms",
            {"user_id": "u1", "permissions": [], "to": "+243000000000", "body": "x"},
        )


def test_workflow_handler_does_not_bypass_tool_confirmation() -> None:
    handler = create_registry_agent_handler(
        InMemoryAgentRegistry(),
        tool_registry=_registry(confirmation_required=True),
    )

    with pytest.raises(PermissionError, match="Confirmation explicite requise"):
        handler(
            "communication-agent",
            "send_sms",
            {
                "user_id": "u1",
                "permissions": ["communication:send"],
                "to": "+243000000000",
                "body": "x",
            },
        )


def test_tool_registry_rejects_missing_permission_context() -> None:
    registry = _registry()
    with pytest.raises(PermissionError, match="Permissions explicites requises"):
        registry.execute("send_sms", "u1", {"to": "+243000000000", "body": "x"})


def test_tool_registry_rejects_arguments_that_do_not_match_schema() -> None:
    registry = InMemoryToolRegistry()
    registry.register(
        ToolDefinition(
            tool_id="lookup",
            name="Lookup",
            agent_ids=["city-agent"],
            permissions=["geo:read"],
            input_schema={
                "type": "object",
                "required": ["query"],
                "properties": {"query": {"type": "string"}},
                "additionalProperties": False,
            },
        ),
        ConnectorToolBinding(connector_id="maps", operation="search_places"),
    )

    with pytest.raises(ValueError, match="Paramètres invalides pour lookup"):
        registry.execute(
            "lookup",
            "u1",
            {"query": {"unexpected": "object"}},
            agent_id="city-agent",
            permissions=["geo:read"],
        )


def test_tool_registry_rejects_values_outside_schema_enum() -> None:
    registry = InMemoryToolRegistry()
    registry.register(
        ToolDefinition(
            tool_id="search_place",
            name="Search place",
            agent_ids=["city-agent"],
            permissions=["geo:read"],
            input_schema={
                "type": "object",
                "properties": {
                    "node_type": {
                        "type": "string",
                        "enum": ["place", "quarter", "landmark"],
                    }
                },
                "additionalProperties": False,
            },
        ),
        ConnectorToolBinding(connector_id="maps", operation="search_places"),
    )

    with pytest.raises(ValueError, match="valeur hors enum autorisé"):
        registry.execute(
            "search_place",
            "u1",
            {"node_type": "unsupported"},
            agent_id="city-agent",
            permissions=["geo:read"],
        )


def test_json_schema_enum_does_not_treat_boolean_as_number() -> None:
    assert _schema_error(True, {"enum": [1]}) == "$: valeur hors enum autorisé"
    assert _schema_error(1, {"enum": [1.0]}) is None


@pytest.mark.asyncio
async def test_tool_registry_rejects_success_without_schema_data() -> None:
    registry = InMemoryToolRegistry()

    def handler(_user_id, _params, _context):
        return {"status": "SUCCESS", "verified": True}

    registry.register(
        ToolDefinition(
            tool_id="lookup",
            name="Lookup",
            agent_ids=["city-agent"],
            permissions=["geo:read"],
            output_schema={"type": "object"},
        ),
        handler=handler,
    )

    with pytest.raises(ValueError, match=r"\$\.data absent"):
        await registry.execute_async(
            "lookup",
            "u1",
            agent_id="city-agent",
            permissions=["geo:read"],
        )

