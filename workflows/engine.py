"""Workflow Engine — parse YAML et exécution par graphe de tâches parallèle."""

from __future__ import annotations

import asyncio
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Callable

import yaml


class StepStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    SKIPPED = "SKIPPED"
    FAILED = "FAILED"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    RETRYING = "RETRYING"
    CANCELLED = "CANCELLED"


@dataclass
class WorkflowStep:
    id: str
    agent: str
    action: str
    timeout_ms: int = 10000
    optional: bool = False
    requires_confirmation: bool = False
    requires_authentication: bool = False
    requires_permission: str | None = None
    condition: str | None = None
    depends_on: list[str] = field(default_factory=list)


@dataclass
class WorkflowDefinition:
    id: str
    name: str
    version: str
    priority: str
    domain: str
    description: str
    triggers: dict[str, Any]
    agents: list[dict[str, str]]
    steps: list[WorkflowStep]
    policies: list[str] = field(default_factory=list)
    audit: str = "optional"
    integration_mode: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class StepResult:
    step_id: str
    agent: str
    action: str
    status: StepStatus
    output: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    started_at: str | None = None
    completed_at: str | None = None


@dataclass
class WorkflowExecution:
    execution_id: str
    workflow_id: str
    status: str
    step_results: dict[str, StepResult] = field(default_factory=dict)
    levels_executed: list[list[str]] = field(default_factory=list)
    started_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    completed_at: str | None = None
    attempts: dict[str, int] = field(default_factory=dict)
    idempotency_key: str | None = None


AgentHandler = Callable[[str, str, dict[str, Any]], dict[str, Any]]


class WorkflowEngine:
    """
    Charge les workflows YAML TESS et les exécute via un graphe de tâches
    avec parallélisation par niveaux de dépendances.
    """

    SUPPORTED = (
        "fire_incident",
        "medical_emergency",
        "traffic_query",
        "abuse_report",
        "navigation",
        "home_automation",
        "banking_query",
    )

    def __init__(
        self,
        workflows_dir: Path | None = None,
        agent_handler: AgentHandler | None = None,
        max_workers: int = 8,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.05,
    ) -> None:
        root = Path(__file__).resolve().parents[1]
        self.workflows_dir = workflows_dir or (root / "workflows")
        self._workflows: dict[str, WorkflowDefinition] = {}
        self._agent_handler = agent_handler or self._default_agent_handler
        self._executor = ThreadPoolExecutor(max_workers=max_workers)
        self.max_retries = max(0, max_retries)
        self.retry_backoff_seconds = max(0.0, retry_backoff_seconds)
        self._executions: dict[str, WorkflowExecution] = {}
        self.reload()

    def reload(self) -> None:
        self._workflows.clear()
        for name in self.SUPPORTED:
            path = self.workflows_dir / f"{name}.yaml"
            if path.exists():
                self._workflows[name] = self._parse_yaml(path)

    def list_workflows(self) -> list[str]:
        return list(self._workflows.keys())

    def get_workflow(self, workflow_id: str) -> WorkflowDefinition | None:
        return self._workflows.get(workflow_id)

    def _parse_yaml(self, path: Path) -> WorkflowDefinition:
        with path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f)
        steps = [
            WorkflowStep(
                id=s["id"],
                agent=s["agent"],
                action=s["action"],
                timeout_ms=s.get("timeout_ms", 10000),
                optional=s.get("optional", False),
                requires_confirmation=s.get("requires_confirmation", False),
                requires_authentication=s.get("requires_authentication", False),
                requires_permission=s.get("requires_permission"),
                condition=s.get("condition"),
                depends_on=s.get("depends_on", []),
            )
            for s in data.get("steps", [])
        ]
        step_ids = [step.id for step in steps]
        if len(step_ids) != len(set(step_ids)):
            raise ValueError(f"Étapes dupliquées dans {path.name}")
        known = set(step_ids)
        unknown = {dependency for step in steps for dependency in step.depends_on if dependency not in known}
        if unknown:
            raise ValueError(f"Dépendances inconnues dans {path.name}: {sorted(unknown)}")
        return WorkflowDefinition(
            id=data["id"],
            name=data["name"],
            version=data.get("version", "1.0"),
            priority=data.get("priority", "P4"),
            domain=data.get("domain", "general"),
            description=data.get("description", "").strip(),
            triggers=data.get("triggers", {}),
            agents=data.get("agents", []),
            steps=steps,
            policies=data.get("policies", []),
            audit=data.get("audit", "optional"),
            integration_mode=data.get("integration_mode"),
            raw=data,
        )

    def build_task_graph(self, workflow: WorkflowDefinition) -> list[list[str]]:
        """
        Construit les niveaux d'exécution parallèle.
        Dépendances : ordre séquentiel implicite + références dans conditions.
        """
        deps: dict[str, set[str]] = {s.id: set(s.depends_on) for s in workflow.steps}
        prev_id: str | None = None

        for step in workflow.steps:
            if prev_id and not deps[step.id]:
                deps[step.id].add(prev_id)
            if step.condition:
                for ref in re.findall(r"([a-zA-Z_][\w]*)\.", step.condition):
                    if ref in deps:
                        deps[step.id].add(ref)
            prev_id = step.id

        remaining = {s.id for s in workflow.steps}
        completed: set[str] = set()
        levels: list[list[str]] = []

        while remaining:
            ready = sorted(
                sid for sid in remaining if deps[sid].issubset(completed)
            )
            if not ready:
                raise RuntimeError(
                    f"Dépendances circulaires ou invalides dans {workflow.id}: {remaining}"
                )
            levels.append(ready)
            completed.update(ready)
            remaining -= set(ready)

        return levels

    async def execute(
        self,
        workflow_id: str,
        context: dict[str, Any] | None = None,
        *,
        auto_confirm: bool = False,
        idempotency_key: str | None = None,
        cancellation_event: asyncio.Event | None = None,
        agent_handler: AgentHandler | None = None,
    ) -> WorkflowExecution:
        workflow = self.get_workflow(workflow_id)
        if workflow is None:
            raise ValueError(f"Workflow inconnu: {workflow_id}")

        ctx = context or {}
        cache_key = idempotency_key or f"{workflow_id}:{ctx.get('mission_id', '')}:{ctx.get('correlation_id', '')}"
        cached = self._executions.get(cache_key)
        if cached and cached.status in {"COMPLETED", "FAILED", "CANCELLED", "WAITING_APPROVAL"}:
            return cached
        execution = WorkflowExecution(
            execution_id=f"wf_{uuid.uuid4().hex[:12]}",
            workflow_id=workflow_id,
            status="RUNNING",
            idempotency_key=cache_key,
        )
        self._executions[cache_key] = execution
        # Propager explicitement l'approbation au handler Tool Registry. Sans
        # cela, une étape YAML pouvait être autorisée tout en exécutant un
        # tool sensible sans preuve de confirmation.
        ctx = {
            **ctx,
            "workflow_id": workflow_id,
            "execution_id": execution.execution_id,
            "confirmation_present": bool(ctx.get("confirmation_present", auto_confirm)),
            "confirmed": bool(ctx.get("confirmed", auto_confirm)),
        }
        levels = self.build_task_graph(workflow)
        step_map = {s.id: s for s in workflow.steps}

        for level in levels:
            if cancellation_event and cancellation_event.is_set():
                execution.status = "CANCELLED"
                execution.completed_at = datetime.utcnow().isoformat()
                for step in workflow.steps:
                    if step.id not in execution.step_results:
                        execution.step_results[step.id] = StepResult(step.id, step.agent, step.action, StepStatus.CANCELLED, error="Exécution annulée")
                return execution
            execution.levels_executed.append(level)
            tasks = [
                self._run_step(
                    step_map[step_id],
                    ctx,
                    auto_confirm=auto_confirm,
                    execution=execution,
                    cancellation_event=cancellation_event,
                    agent_handler=agent_handler or self._agent_handler,
                )
                for step_id in level
            ]
            results = await asyncio.gather(*tasks)
            for result in results:
                execution.step_results[result.step_id] = result
                ctx.setdefault("steps", {})[result.step_id] = result.output

            waiting = [r for r in results if r.status == StepStatus.WAITING_APPROVAL]
            if waiting:
                execution.status = "WAITING_APPROVAL"
                execution.completed_at = datetime.utcnow().isoformat()
                return execution

            failed = [
                r for r in results
                if r.status == StepStatus.FAILED
                and not step_map[r.step_id].optional
            ]
            if failed:
                execution.status = "FAILED"
                execution.completed_at = datetime.utcnow().isoformat()
                return execution

            skipped_required = [
                r for r in results
                if r.status == StepStatus.SKIPPED
                and not step_map[r.step_id].optional
            ]
            if skipped_required:
                execution.status = "FAILED"
                execution.completed_at = datetime.utcnow().isoformat()
                return execution

        # A workflow is complete only when every non-optional step really
        # returned SUCCESS.  SKIPPED, WAITING_APPROVAL and CANCELLED are not
        # successful external execution.
        required_steps = [step for step in workflow.steps if not step.optional]
        if any(
            execution.step_results.get(step.id) is None
            or execution.step_results[step.id].status != StepStatus.SUCCESS
            for step in required_steps
        ):
            execution.status = "FAILED"
        else:
            execution.status = "COMPLETED"
        execution.completed_at = datetime.utcnow().isoformat()
        return execution

    def execute_sync(
        self,
        workflow_id: str,
        context: dict[str, Any] | None = None,
        *,
        auto_confirm: bool = False,
    ) -> WorkflowExecution:
        return asyncio.run(self.execute(workflow_id, context, auto_confirm=auto_confirm))

    async def _run_step(
        self,
        step: WorkflowStep,
        ctx: dict[str, Any],
        *,
        auto_confirm: bool,
        execution: WorkflowExecution,
        cancellation_event: asyncio.Event | None = None,
        agent_handler: AgentHandler | None = None,
    ) -> StepResult:
        started = datetime.utcnow().isoformat()

        if step.condition and not self._evaluate_condition(step.condition, ctx):
            return StepResult(
                step_id=step.id,
                agent=step.agent,
                action=step.action,
                status=StepStatus.SKIPPED,
                output={"reason": f"condition non satisfaite: {step.condition}"},
                started_at=started,
                completed_at=datetime.utcnow().isoformat(),
            )

        if cancellation_event and cancellation_event.is_set():
            return StepResult(step.id, step.agent, step.action, StepStatus.CANCELLED, error="Exécution annulée", started_at=started, completed_at=datetime.utcnow().isoformat())

        if step.requires_confirmation and not auto_confirm:
            return StepResult(
                step_id=step.id,
                agent=step.agent,
                action=step.action,
                status=StepStatus.WAITING_APPROVAL,
                output={"requires_confirmation": True},
                started_at=started,
                completed_at=datetime.utcnow().isoformat(),
            )

        if step.requires_permission:
            perms: list[str] = ctx.get("permissions", [])
            if step.requires_permission not in perms:
                return StepResult(
                    step_id=step.id,
                    agent=step.agent,
                    action=step.action,
                    status=StepStatus.FAILED if not step.optional else StepStatus.SKIPPED,
                    error=f"Permission manquante: {step.requires_permission}",
                    started_at=started,
                    completed_at=datetime.utcnow().isoformat(),
                )

        loop = asyncio.get_event_loop()
        last_error = "Erreur d'exécution"
        for attempt in range(1, self.max_retries + 2):
            execution.attempts[step.id] = attempt
            if cancellation_event and cancellation_event.is_set():
                return StepResult(step.id, step.agent, step.action, StepStatus.CANCELLED, error="Exécution annulée", started_at=started, completed_at=datetime.utcnow().isoformat())
            try:
                output = await asyncio.wait_for(
                    loop.run_in_executor(
                        self._executor,
                        agent_handler or self._agent_handler,
                        step.agent,
                        step.action,
                        ctx,
                    ),
                    timeout=step.timeout_ms / 1000,
                )
                if not isinstance(output, dict):
                    raise TypeError("Le handler doit retourner un objet JSON")
                output_status = str(output.get("status", "")).upper()
                if output_status == "WAITING_APPROVAL":
                    return StepResult(
                        step.id,
                        step.agent,
                        step.action,
                        StepStatus.WAITING_APPROVAL,
                        output=output,
                        error="Confirmation explicite requise",
                        started_at=started,
                        completed_at=datetime.utcnow().isoformat(),
                    )
                if (
                    output.get("executed") is False
                    or output_status in {"NOT_EXECUTED", "UNAVAILABLE", "SIMULATED"}
                    or (
                        self._requires_verified_result(step.action)
                        and (
                            output.get("verified") is False
                            or output.get("mode") in {"MOCK", "SIMULATED", "local_simulation", "emergency_workflow"}
                        )
                    )
                ):
                    return StepResult(
                        step.id,
                        step.agent,
                        step.action,
                        StepStatus.FAILED,
                        output=output,
                        error="Résultat non vérifié : aucune exécution réelle confirmée",
                        started_at=started,
                        completed_at=datetime.utcnow().isoformat(),
                    )
                return StepResult(step.id, step.agent, step.action, StepStatus.SUCCESS, output=output, started_at=started, completed_at=datetime.utcnow().isoformat())
            except asyncio.TimeoutError:
                last_error = f"Timeout après {step.timeout_ms}ms"
            except Exception as exc:  # noqa: BLE001 — frontière agent/tool
                last_error = str(exc)[:500]
            if attempt <= self.max_retries:
                await asyncio.sleep(self.retry_backoff_seconds * (2 ** (attempt - 1)))
        status = StepStatus.SKIPPED if step.optional else StepStatus.FAILED
        return StepResult(step.id, step.agent, step.action, status, error=last_error, started_at=started, completed_at=datetime.utcnow().isoformat())

    @staticmethod
    def _requires_verified_result(action: str) -> bool:
        """Return true for actions that claim an external side effect."""
        normalized = action.lower()
        return any(
            token in normalized
            for token in (
                "contact", "dispatch", "send", "call", "sms", "notify",
                "request", "transfer", "payment", "purchase", "control",
                "report", "submit", "broadcast", "activate", "deactivate",
            )
        )

    @staticmethod
    def _evaluate_condition(condition: str, ctx: dict[str, Any]) -> bool:
        steps: dict[str, Any] = ctx.get("steps", {})
        intent: dict[str, Any] = ctx.get("intent", {})

        if "triage.severity >= HIGH" in condition:
            triage = steps.get("triage", {})
            severity = triage.get("severity", "LOW")
            return severity in ("HIGH", "CRITICAL")

        if "assess_risk.level >= HIGH" in condition:
            risk = steps.get("assess_risk", {})
            return risk.get("level") in ("HIGH", "CRITICAL")

        if "intent.action == transfer" in condition:
            return intent.get("action") == "transfer"

        return True

    @staticmethod
    def _default_agent_handler(agent: str, action: str, ctx: dict[str, Any]) -> dict[str, Any]:
        """Fallback local explicite pour développement hors connecteurs."""
        outputs: dict[tuple[str, str], dict[str, Any]] = {
            ("fire-agent", "classify_incident"): {"severity": "CRITICAL", "type": "structure_fire"},
            ("location-agent", "get_user_location"): {
                "lat": ctx.get("lat", -1.6792),
                "lon": ctx.get("lon", 29.2356),
                "city": "Goma",
            },
            ("fire-agent", "contact_fire_department"): {"dispatched": True, "eta_min": 8},
            ("communication-agent", "push_notification"): {"sent": True},
            ("audit-agent", "log_action"): {"logged": True},
            ("medical-agent", "triage"): {"severity": "HIGH", "symptoms": ctx.get("symptoms", [])},
            ("medical-agent", "find_hospital"): {"hospital": "Hôpital Heal Africa", "distance_km": 2.1},
            ("medical-agent", "request_ambulance"): {"requested": True},
            ("traffic-agent", "get_traffic_status"): {"congestion": "moderate"},
            ("traffic-agent", "suggest_route"): {"route_id": "r_001", "duration_min": 18},
            ("legal-agent", "report_abuse"): {"case_id": f"case_{uuid.uuid4().hex[:8]}"},
            ("security-agent", "assess_risk"): {"level": "HIGH"},
            ("supervisor-agent", "escalate"): {"escalated": True},
            ("mapping-agent", "geocode"): {"address": ctx.get("destination", "Goma centre")},
            ("location-agent", "calculate_route"): {"distance_km": 4.5, "duration_min": 15},
            ("home-agent", "list_devices"): {"devices": ["light_living", "door_main"]},
            ("home-agent", "control_device"): {"controlled": True},
            ("security-agent", "verify_identity"): {"authenticated": True},
            ("banking-agent", "check_balance"): {"balance": 1250.0, "currency": "USD"},
            ("banking-agent", "transfer_funds"): {"transfer_id": f"tx_{uuid.uuid4().hex[:8]}"},
        }
        key = (agent, action)
        if key in outputs:
            return {**outputs[key], "agent": agent, "action": action, "mode": "local_simulation", "verified": False}
        return {"agent": agent, "action": action, "status": "unavailable", "mode": "local_simulation", "verified": False}
