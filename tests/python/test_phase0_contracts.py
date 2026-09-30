"""Contract tests for the architecture-only foundation."""

from datetime import timezone

import pytest

from packages.contracts.python.tess_contracts import (
    AgentManifest,
    EventEnvelope,
    MissionSpec,
    ToolManifest,
)


def test_mission_contract_generates_trace_ids() -> None:
    mission = MissionSpec(requester_user_id="user_1", goal="architecture review")
    assert mission.mission_id.startswith("mission_")
    assert mission.request_id.startswith("request_")
    assert mission.correlation_id.startswith("corr_")
    assert mission.created_at.tzinfo == timezone.utc


def test_agent_manifest_is_disabled_by_default() -> None:
    manifest = AgentManifest(
        agent_id="example-agent",
        name="Example Agent",
        version="0.1.0",
        description="Architecture-only agent.",
        owner="platform",
    )
    assert manifest.status.value == "DISABLED"
    assert manifest.risk_level.value == "LOW"


def test_side_effect_tool_requires_confirmation() -> None:
    with pytest.raises(ValueError):
        ToolManifest(
            tool_id="send-message",
            name="Send message",
            version="0.1.0",
            description="Reserved side-effect tool.",
            input_schema_ref="schemas/send-message.input.json",
            output_schema_ref="schemas/send-message.output.json",
            side_effects=True,
            confirmation_required=False,
        )


def test_secret_bearing_event_payload_is_rejected() -> None:
    with pytest.raises(ValueError):
        EventEnvelope(
            event_type="TestEvent",
            producer="test",
            correlation_id="corr_test",
            payload={"api_key": "must-never-be-here"},
        )