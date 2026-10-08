"""Tests agents Core + Urgence."""

import pytest

from agents.base.agent import AgentHandleInput
from agents.bootstrap import bootstrap_core_emergency


@pytest.fixture
def bootstrap():
    return bootstrap_core_emergency()


@pytest.mark.asyncio
async def test_bootstrap_agent_count(bootstrap):
    assert len(bootstrap.agent_registry.list_definitions()) == 12


@pytest.mark.asyncio
async def test_fire_incident_workflow(bootstrap):
    emergency = bootstrap.agent_registry.get("emergency-agent")
    result = await emergency.handle(
        AgentHandleInput(
            intent="Il y a un incendie dans une maison",
            context={
                "user_permissions": ["location:read", "emergency:*"],
                "workflow": "fire_incident",
            },
            mission_id="mis_fire_1",
            correlation_id="corr_fire_1",
        )
    )
    assert result.status == "DELEGATED"
    assert result.output["workflow"] == "fire_incident"
    history = bootstrap.event_bus.get_history("corr_fire_1")
    assert any(e.event_type == "emergency.workflow.started" for e in history)


@pytest.mark.asyncio
async def test_medical_emergency_workflow(bootstrap):
    emergency = bootstrap.agent_registry.get("emergency-agent")
    result = await emergency.handle(
        AgentHandleInput(
            intent="Besoin ambulance personne inconsciente",
            context={
                "user_permissions": ["location:read", "medical:*"],
                "workflow": "medical_emergency",
            },
            mission_id="mis_med_1",
            correlation_id="corr_med_1",
        )
    )
    assert result.output["workflow"] == "medical_emergency"
    triage = next(
        s for s in result.output["orchestration"]["results"] if s.get("step_id") == "triage"
    )
    assert triage["output"]["severity"] == "CRITICAL"
