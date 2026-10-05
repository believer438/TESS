"""Workflow incident incendie — aligné sur workflows/fire_incident.yaml."""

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
    timeout_ms: int = 5000


FIRE_INCIDENT_STEPS: list[WorkflowStep] = [
    WorkflowStep(id="classify", agent_id="fire-agent", action="classify_incident"),
    WorkflowStep(
        id="locate",
        agent_id="location-agent",
        action="get_user_location",
        requires_permission="location:read",
        timeout_ms=10000,
    ),
    WorkflowStep(
        id="alert",
        agent_id="fire-agent",
        action="contact_fire_department",
        requires_confirmation=True,
        timeout_ms=30000,
    ),
    WorkflowStep(
        id="notify_user",
        agent_id="communication-agent",
        action="push_notification",
        timeout_ms=5000,
    ),
    WorkflowStep(id="audit", agent_id="audit-agent", action="log_action", timeout_ms=3000),
]


async def run_fire_incident_workflow(ctx: EmergencyOrchestratorContext) -> dict[str, Any]:
    """Exécute le workflow fire_incident via délégation aux agents enregistrés."""
    results: list[dict[str, Any]] = []
    previous_event_id: str | None = None
    resolved_location: str | None = None
    workflow_status = "COMPLETED"

    for step in FIRE_INCIDENT_STEPS:
        agent = ctx.registry.get(step.agent_id)
        if not agent:
            results.append(
                {
                    "step_id": step.id,
                    "status": "SKIPPED",
                    "reason": f"Agent non enregistré: {step.agent_id}",
                }
            )
            workflow_status = "FAILED"
            break

        extra: dict[str, Any] = {
            "workflow": "fire_incident",
            "step_id": step.id,
            "requires_confirmation": step.requires_confirmation,
            "required_permissions": [step.requires_permission]
            if step.requires_permission
            else [],
            "source_agent": step.agent_id,
            "logged_action": step.action,
        }
        if resolved_location:
            extra["location"] = resolved_location

        confirmed = bool(
            ctx.base_context.get("confirmation_present")
            or ctx.base_context.get("confirmed")
            or ctx.base_context.get("auto_confirm")
        )
        if step.requires_confirmation and not confirmed:
            step_output = {
                "step_id": step.id,
                "agent_id": step.agent_id,
                "action": step.action,
                "status": "WAITING_APPROVAL",
                "message": "Confirmation explicite requise; aucune alerte externe n'a été envoyée.",
                "output": {"requires_confirmation": True, "executed": False},
            }
            results.append(step_output)
            workflow_status = "WAITING_APPROVAL"
            break

        handle_input = ctx.build_input(action=step.action, extra=extra)

        result = await agent.handle(handle_input)
        if step.id == "locate" and result.output:
            resolved_location = str(result.output.get("location", resolved_location))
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
                event_type=f"workflow.fire_incident.{step.id}",
                producer="emergency-agent",
                correlation_id=ctx.correlation_id,
                payload={"step": step_output, "mission_id": ctx.mission_id},
                causation_id=previous_event_id,
            )
            await ctx.event_bus.publish(event)
            previous_event_id = event.event_id

    return {
        "workflow_id": "fire_incident",
        "mission_id": ctx.mission_id,
        "steps_completed": len(results),
        "results": results,
        "status": workflow_status,
    }
