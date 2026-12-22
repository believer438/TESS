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


class RetryableStepError(Exception):
    """Échec temporaire explicitement signalé par un handler sans effet externe."""


@dataclass
class RuntimeResult:
    mission_id: str
    status: str
    outputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    approvals: list[str] = field(default_factory=list)


class AutonomousRuntime:
    def __init__(
        self,
        *,
        gatekeeper: AutonomyGatekeeper,
        event_bus: AsyncEventBus | None = None,
    ) -> None:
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
        plan_error = self._validate_plan(plan)
        if plan_error:
            result.status = "REJECTED"
            result.errors["plan"] = plan_error
            return result
        started = time.monotonic()
        completed: set[str] = set()
        pending = list(plan.steps)
        while pending:
            if time.monotonic() - started > plan.budget.max_runtime_seconds:
                result.status = "TIMEOUT"
                result.errors["runtime"] = "Budget de temps dépassé"
                break
            ready = [step for step in pending if all(dep in completed for dep in step.depends_on)]
            if not ready:
                result.status = "FAILED"
                result.errors["plan"] = "Dépendance circulaire ou inconnue"
                break
            batch = ready[: plan.budget.max_parallel_steps]
            deadline = started + plan.budget.max_runtime_seconds
            outcomes = await asyncio.gather(*(
                self._execute_step(step, plan, result, deadline=deadline)
                for step in batch
            ))
            for step, output, error in outcomes:
                pending.remove(step)
                if error:
                    if error.startswith("RUNTIME_STOPPED:"):
                        result.status = "STOPPED"
                        result.errors[step.step_id] = error.removeprefix("RUNTIME_STOPPED:")
                        return result
                    if error.startswith("APPROVAL_REQUIRED:"):
                        result.status = "WAITING_HUMAN"
                        result.errors[step.step_id] = error
                        return result
                    result.errors[step.step_id] = error
                    self.gatekeeper.record_failure(step.agent_id)
                    result.status = "FAILED"
                    return result
                result.outputs[step.step_id] = output
                self.gatekeeper.record_success(step.agent_id)
                completed.add(step.step_id)
        if result.status == "RUNNING":
            result.status = "COMPLETED"
        return result

    @classmethod
    def _validate_plan(cls, plan: AutonomyPlan) -> str | None:
        step_ids = [step.step_id for step in plan.steps]
        if len(step_ids) != len(set(step_ids)):
            return "Identifiants d'étape dupliqués"
        known_steps = set(step_ids)
        for step in plan.steps:
            if step.step_id in step.depends_on:
                return f"Dépendance circulaire sur l'étape {step.step_id}"
            unknown = sorted(set(step.depends_on) - known_steps)
            if unknown:
                return f"Dépendance inconnue pour {step.step_id}: {', '.join(unknown)}"

        completed: set[str] = set()
        remaining = {step.step_id: step for step in plan.steps}
        while remaining:
            ready = [
                step_id for step_id, step in remaining.items()
                if set(step.depends_on) <= completed
            ]
            if not ready:
                return "Le plan contient une dépendance circulaire"
            completed.update(ready)
            for step_id in ready:
                remaining.pop(step_id)

        external_calls = sum(cls._requires_verified_result(step.action) for step in plan.steps)
        if external_calls > plan.budget.max_external_calls:
            return "Budget max_external_calls dépassé"
        return None

    def _gatekeeper_denial(self, step: AutonomyStep) -> str | None:
        if self.gatekeeper.lockdown or self.gatekeeper.state.value == "STOPPED":
            return self.gatekeeper.reason or "Gatekeeper arrêté"
        allowed, reason = self.gatekeeper.can_execute(
            step.risk_level,
            agent_id=step.agent_id,
            autonomy_level=step.autonomy_level,
        )
        if allowed:
            return None
        if step.risk_level.value == "CRITICAL" and "approbation humaine" in reason.casefold():
            return None
        return reason

    async def _execute_step(
        self,
        step: AutonomyStep,
        plan: AutonomyPlan,
        result: RuntimeResult,
        *,
        deadline: float,
    ) -> tuple[AutonomyStep, dict[str, Any], str | None]:
        denial = self._gatekeeper_denial(step)
        if denial:
            return step, {}, f"RUNTIME_STOPPED:{denial}" if (
                self.gatekeeper.lockdown or self.gatekeeper.state.value == "STOPPED"
            ) else denial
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
        denial = self._gatekeeper_denial(step)
        if denial:
            return step, {}, f"RUNTIME_STOPPED:{denial}" if (
                self.gatekeeper.lockdown or self.gatekeeper.state.value == "STOPPED"
            ) else denial
        handler = self._handlers.get(step.agent_id)
        if handler is None:
            return step, {}, f"Agent non enregistré: {step.agent_id}"
        if self.event_bus:
            await self.event_bus.publish(
                create_event_envelope(
                    "AUTONOMOUS_STEP_STARTED",
                    "autonomy-runtime",
                    plan.correlation_id,
                    {
                        "mission_id": plan.mission_id,
                        "step_id": step.step_id,
                        "agent_id": step.agent_id,
                    },
                )
            )
        external_action = self._requires_verified_result(step.action)
        for attempt in range(plan.budget.max_retries_per_step + 1):
            try:
                remaining_seconds = deadline - time.monotonic()
                if remaining_seconds <= 0:
                    return step, {}, "TimeoutError: budget total d'exécution dépassé"
                output = await asyncio.wait_for(
                    handler(step, step.payload), timeout=remaining_seconds
                )
                if external_action:
                    output_status = str(output.get("status", "")).upper()
                    if (
                        output.get("executed") is False
                        or output.get("verified") is not True
                        or output_status
                        in {"FAILED", "UNAVAILABLE", "SIMULATED", "NOT_EXECUTED"}
                    ):
                        return (
                            step,
                            {},
                            "UNVERIFIED_RESULT: aucune preuve d'exécution externe confirmée",
                        )
                return step, output, None
            except RetryableStepError as exc:
                if external_action:
                    return (
                        step,
                        {},
                        f"EXTERNAL_RETRY_REFUSED: résultat de livraison incertain ({exc})",
                    )
                if attempt >= plan.budget.max_retries_per_step:
                    return step, {}, f"{type(exc).__name__}: {exc}"
            except Exception as exc:  # frontière contrôlée agent
                return step, {}, f"{type(exc).__name__}: {exc}"
        return step, {}, "Échec inattendu après les tentatives autorisées"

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
