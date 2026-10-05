"""Boucle d'exécution autonome bornée, observable et annulable."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from core.autonomy.gatekeeper import AutonomyGatekeeper
from core.autonomy.models import ApprovalRequest, AutonomyPlan, AutonomyStep
from core.events.bus import AsyncEventBus, create_event_envelope


Handler = Callable[[AutonomyStep, dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass
class RuntimeResult:
    mission_id: str
    status: str
    outputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    approvals: list[str] = field(default_factory=list)


class AutonomousRuntime:
    def __init__(self, *, gatekeeper: AutonomyGatekeeper, event_bus: AsyncEventBus | None = None) -> None:
        self.gatekeeper = gatekeeper
        self.event_bus = event_bus
        self._handlers: dict[str, Handler] = {}

    def register(self, agent_id: str, handler: Handler) -> None:
        if agent_id in self._handlers:
            raise ValueError(f"Handler déjà enregistré: {agent_id}")
        self._handlers[agent_id] = handler

    async def execute(self, plan: AutonomyPlan) -> RuntimeResult:
        result = RuntimeResult(mission_id=plan.mission_id, status="RUNNING")
        if len(plan.steps) > plan.budget.max_steps:
            result.status = "REJECTED"
            result.errors["plan"] = "Budget max_steps dépassé"
            return result
        started = time.monotonic()
        completed: set[str] = set()
        pending = list(plan.steps)
        while pending:
            if time.monotonic() - started > plan.budget.max_runtime_seconds:
                result.status = "TIMEOUT"
                result.errors["runtime"] = "Budget de temps dépassé"
                break
            current_step = pending[0]
            allowed, reason = self.gatekeeper.can_execute(
                current_step.risk_level,
                agent_id=current_step.agent_id,
                autonomy_level=current_step.autonomy_level,
            )
            if not allowed and self.gatekeeper.state.value == "STOPPED":
                result.status = "STOPPED"
                result.errors["gatekeeper"] = reason
                break
            if not allowed and current_step.risk_level.value != "CRITICAL":
                result.status = "REJECTED"
                result.errors[current_step.step_id] = reason
                break
            ready = [step for step in pending if all(dep in completed for dep in step.depends_on)]
            if not ready:
                result.status = "FAILED"
                result.errors["plan"] = "Dépendance circulaire ou inconnue"
                break
            batch = ready[: plan.budget.max_parallel_steps]
            outcomes = await asyncio.gather(*(self._execute_step(step, plan, result) for step in batch))
            for step, output, error in outcomes:
                pending.remove(step)
                if error:
                    self.gatekeeper.record_failure(step.agent_id)
                    if error.startswith("APPROVAL_REQUIRED:"):
                        result.status = "WAITING_HUMAN"
                        result.errors[step.step_id] = error
                        return result
                    result.errors[step.step_id] = error
                    result.status = "FAILED"
                    return result
                result.outputs[step.step_id] = output
                self.gatekeeper.record_success(step.agent_id)
                completed.add(step.step_id)
        if result.status == "RUNNING":
            result.status = "COMPLETED"
        return result

    async def _execute_step(self, step: AutonomyStep, plan: AutonomyPlan, result: RuntimeResult) -> tuple[AutonomyStep, dict[str, Any], str | None]:
        if step.requires_approval or step.risk_level.value in {"HIGH", "CRITICAL"}:
            previous = self.gatekeeper.approvals.find(plan.mission_id, step.step_id)
            if previous and previous.status == "APPROVED":
                pass
            elif previous and previous.status == "REJECTED":
                return step, {}, f"APPROVAL_REJECTED:{previous.approval_id}"
            else:
                request = await self.gatekeeper.approvals.request(
                    ApprovalRequest(
                        mission_id=plan.mission_id, step_id=step.step_id, agent_id=step.agent_id,
                        action=step.action, risk_level=step.risk_level,
                        reason="Validation humaine requise avant exécution",
                    )
                )
                result.approvals.append(request.approval_id)
                return step, {}, f"APPROVAL_REQUIRED:{request.approval_id}"
        handler = self._handlers.get(step.agent_id)
        if handler is None:
            return step, {}, f"Agent non enregistré: {step.agent_id}"
        if self.event_bus:
            await self.event_bus.publish(create_event_envelope("AUTONOMOUS_STEP_STARTED", "autonomy-runtime", plan.correlation_id, {"mission_id": plan.mission_id, "step_id": step.step_id, "agent_id": step.agent_id}))
        try:
            output = await asyncio.wait_for(handler(step, step.payload), timeout=plan.budget.max_runtime_seconds)
            if self._requires_verified_result(step.action):
                output_status = str(output.get("status", "")).upper()
                if (
                    output.get("executed") is False
                    or output.get("verified") is not True
                    or output_status in {"FAILED", "UNAVAILABLE", "SIMULATED", "NOT_EXECUTED"}
                ):
                    return step, {}, "UNVERIFIED_RESULT: aucune preuve d'exécution externe confirmée"
            return step, output, None
        except Exception as exc:  # frontière contrôlée agent
            return step, {}, f"{type(exc).__name__}: {exc}"

    @staticmethod
    def _requires_verified_result(action: str) -> bool:
        """External side effects cannot complete without connector evidence."""
        normalized = action.casefold()
        return any(
            token in normalized
            for token in (
                "call", "contact", "dispatch", "send", "sms", "notify",
                "transfer", "payment", "purchase", "submit", "activate",
                "deactivate", "control", "report",
            )
        )
