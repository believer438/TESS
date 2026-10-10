"""Régressions de sécurité sur le chemin Workflow → Agent → Tool."""

import pytest

from agents.base.registry import InMemoryAgentRegistry
from core.orchestrator.workflow_agent_handler import create_registry_agent_handler
from core.registry.tool_registry import ConnectorToolBinding, InMemoryToolRegistry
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

