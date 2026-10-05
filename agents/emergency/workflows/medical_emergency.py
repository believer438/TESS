"""Workflow urgence médicale — aligné sur workflows/medical_emergency.yaml."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from agents.emergency.emergency_agent import EmergencyOrchestratorContext


@dataclass(frozen=True)
class WorkflowStep:
    id: str
    agent_id: str
    action: str
    requires_confirmation: bool = False
    requires_permission: str | None = None
    condition: str | None = None
    timeout_ms: int = 5000


MEDICAL_EMERGENCY_STEPS: list[WorkflowStep] = [
    WorkflowStep(id="triage", agent_id="medical-agent", action="triage", timeout_ms=10000),
    WorkflowStep(
        id="locate",
        agent_id="location-agent",
        action="get_user_location",
        requires_permission="location:read",
        timeout_ms=10000,
    ),
    WorkflowStep(
        id="find_hospital",
        agent_id="medical-agent",
        action="find_hospital",
        timeout_ms=15000,
    ),
    WorkflowStep(
        id="request_ambulance",
        agent_id="medical-agent",
        action="request_ambulance",
        requires_confirmation=True,
        condition="triage.severity >= HIGH",
        timeout_ms=30000,
    ),
    WorkflowStep(id="audit", agent_id="audit-agent", action="log_action", timeout_ms=3000),
]


async def run_medical_emergency_workflow(ctx: EmergencyOrchestratorContext) -> dict[str, Any]:
    """Exécute le workflow medical_emergency."""
    results: list[dict[str, Any]] = []
    previous_event_id: str | None = None
    triage_severity: str | None = None
    workflow_status = "COMPLETED"

    for step in MEDICAL_EMERGENCY_STEPS:
        if step.condition and triage_severity is not None:
            if "HIGH" in step.condition and triage_severity not in ("HIGH", "CRITICAL"):
                results.append(
                    {
                        "step_id": step.id,
                        "status": "SKIPPED",
                        "reason": f"Condition non satisfaite: {step.condition}",
                    }
                )
                workflow_status = "FAILED"
                break

        agent = ctx.registry.get(step.agent_id)
        if not agent:
            results.append(
                {
                    "step_id": step.id,
                    "status": "SKIPPED",
                    "reason": f"Agent non enregistré: {step.agent_id}",
                }
            )
            continue

        handle_input = ctx.build_input(
            action=step.action,
            extra={
                "workflow": "medical_emergency",
                "step_id": step.id,
                "requires_confirmation": step.requires_confirmation,
                "required_permissions": [step.requires_permission]
                if step.requires_permission
                else [],
                "triage_severity": triage_severity,
            },
        )

        confirmed = bool(
            ctx.base_context.get("confirmation_present")
            or ctx.base_context.get("confirmed")
            or ctx.base_context.get("auto_confirm")
        )
        if step.requires_confirmation and not confirmed:
            results.append(
                {
                    "step_id": step.id,
                    "agent_id": step.agent_id,
                    "action": step.action,
                    "status": "WAITING_APPROVAL",
                    "message": "Confirmation explicite requise; aucune demande externe n'a été envoyée.",
                    "output": {"requires_confirmation": True, "executed": False},
                }
            )
            workflow_status = "WAITING_APPROVAL"
            break

        result = await agent.handle(handle_input)
        if step.id == "triage" and result.output:
            triage_severity = str(result.output.get("severity", "MEDIUM"))

        step_output = {
            "step_id": step.id,
            "agent_id": step.agent_id,
            "action": step.action,
            "status": result.status,
            "message": result.message,
            "output": result.output,
        }
        results.append(step_output)

        if result.status in {"REJECTED", "FAILED"} or str(result.output.get("status", "")).upper() in {
            "WAITING_APPROVAL",
            "NOT_EXECUTED",
            "UNAVAILABLE",
        }:
            workflow_status = "WAITING_APPROVAL" if str(result.output.get("status", "")).upper() == "WAITING_APPROVAL" else "FAILED"
            break

        if ctx.event_bus:
            from core.events.bus import create_event_envelope

            event = create_event_envelope(
                event_type=f"workflow.medical_emergency.{step.id}",
                producer="emergency-agent",
                correlation_id=ctx.correlation_id,
                payload={"step": step_output, "mission_id": ctx.mission_id},
                causation_id=previous_event_id,
            )
            await ctx.event_bus.publish(event)
            previous_event_id = event.event_id

    return {
        "workflow_id": "medical_emergency",
        "mission_id": ctx.mission_id,
        "steps_completed": len(results),
        "results": results,
        "status": workflow_status,
    }
