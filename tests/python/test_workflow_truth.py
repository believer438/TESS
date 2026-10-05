from connectors.emergency.connector import EmergencyConnector
from workflows.engine import StepStatus, WorkflowEngine


def test_emergency_connector_never_confirms_unconfigured_external_action() -> None:
    result = EmergencyConnector().execute(
        "report_incident",
        {"incident_type": "fire", "location": "Goma"},
    )

    assert result.status.value == "UNAVAILABLE"
    assert result.verified is False
    assert result.data["status"] == "NOT_EXECUTED"
    assert result.error_code == "EXTERNAL_PROVIDER_NOT_CONFIGURED"


def test_workflow_waits_for_confirmation_instead_of_completing() -> None:
    execution = WorkflowEngine().execute_sync(
        "fire_incident",
        {"permissions": ["location:read"]},
        auto_confirm=False,
    )

    assert execution.status == "WAITING_APPROVAL"
    assert execution.step_results["classify"].status == StepStatus.SUCCESS
    assert execution.step_results["locate"].status == StepStatus.SUCCESS
    assert execution.step_results["alert"].status == StepStatus.WAITING_APPROVAL
    assert "notify_user" not in execution.step_results
