"""
Orchestrateur central TESS.

Pipeline obligatoire:
  UNDERSTAND → CONTEXT → RISK → VERIFY → PLAN → ORCHESTRATE → SUPERVISE → REPORT

- Routage intent → agents par capacité/mot-clé
- Exécution parallèle via asyncio.gather
- Priorités P0–P4
- Agent Communication Bus (TASK/RESULT)
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from pydantic import BaseModel, Field

from core.action_gate import ActionGate
from core.audit.logger import AuditLogger, AuditResult
from core.context.engine import ContextEngine
from core.events.bus import AsyncEventBus, EventType, create_event_envelope
from core.intent.engine import IntentEngine
from core.memory import MemorySystem
from core.mission.models import CreateMissionInput, MissionTask
from core.mission.system import MissionSystem, infer_mission_type, risk_to_priority
from core.mission.task_graph import TaskGraph
from core.orchestrator.agent_bus import AgentCommunicationBus
from core.autonomy.secure_bus import SecureAgentBus
from core.orchestrator.planning_agent import ExecutionPlan, PlanningAgent
from core.orchestrator.security import (
    build_delegation_permission,
    build_policy_context,
    build_user_principal,
    evaluate_intent_policy,
)
from core.orchestrator.workflow_agent_handler import (
    bootstrap_workflow_agents,
    create_workflow_engine,
)
from core.orchestrator.supervisor_bridge import SupervisorEventBridge
from core.policy.engine import PolicyEngine
from core.registry.agent_registry import AgentPlugin, AgentRegistry
from core.registry.tool_registry import InMemoryToolRegistry
from core.security.permissions import PermissionEngine
from agents.core.supervisor import SupervisorAction, SupervisorAgent
from core.types.common import (
    AgentHandleInput,
    AgentRouteResult,
    ExecutionStatus,
    Intent,
    MissionStatus,
    OrchestratorPhase,
    OrchestratorResult,
    PolicyDecision,
    RiskLevel,
    TraceContext,
)

from core.types.context_models import IntentResult
from workflows.engine import WorkflowEngine, WorkflowExecution

logger = logging.getLogger(__name__)


class ProcessMessageInput(BaseModel):
    """Entrée utilisateur pour l'orchestrateur."""

    text: str
    session_id: str
    user_id: str
    trace: TraceContext
    context: dict[str, Any] = Field(default_factory=dict)
    authorization: str | None = None


def _classify_risk(text: str) -> RiskLevel:
    lower = text.lower()
    critical = ("incendie", "fire", "urgence", "emergency", "accident grave", "mort", "brûle", "brule")
    high = ("ambulance", "hôpital", "hopital", "hospital", "agression", "abus", "menace")
    medium = ("trafic", "traffic", "retard", "panne")

    if any(k in lower for k in critical):
        return RiskLevel.CRITICAL
    if any(k in lower for k in high):
        return RiskLevel.HIGH
    if any(k in lower for k in medium):
        return RiskLevel.MEDIUM
    return RiskLevel.LOW


def _classify_domain(text: str, agents: list[AgentPlugin]) -> str:
    for agent in agents:
        if any(kw.lower() in text.lower() for kw in agent.definition.keywords):
            return agent.definition.supported_domains[0] if agent.definition.supported_domains else "general"
    return "general"


class TessOrchestrator:
    """
    Chef d'orchestre TESS — coordonne agents, missions et événements.

    Les agents s'enregistrent dynamiquement via AgentRegistry.register()
    sans modifier ce module.
    """

    def __init__(
        self,
        agent_registry: AgentRegistry,
        mission_system: MissionSystem,
        event_bus: AsyncEventBus,
        agent_bus: AgentCommunicationBus | None = None,
        planning_agent: PlanningAgent | None = None,
        *,
        memory: MemorySystem | None = None,
        context_engine: ContextEngine | None = None,
        intent_engine: IntentEngine | None = None,
        intent_classifier: Any | None = None,
        workflow_engine: WorkflowEngine | None = None,
        action_gate: ActionGate | None = None,
        audit_logger: AuditLogger | None = None,
        policy_engine: PolicyEngine | None = None,
        permission_engine: PermissionEngine | None = None,
        supervisor: SupervisorAgent | None = None,
        supervisor_bridge: SupervisorEventBridge | None = None,
        tool_registry: InMemoryToolRegistry | None = None,
    ) -> None:
        self.agent_registry = agent_registry
        self.tool_registry = tool_registry
        self.mission_system = mission_system
        self.event_bus = event_bus
        self.agent_bus = agent_bus or AgentCommunicationBus()
        self.planning_agent = planning_agent or PlanningAgent(agent_registry)
        self.memory = memory or MemorySystem()
        self.context_engine = context_engine or ContextEngine(self.memory)
        self.intent_engine = intent_engine or IntentEngine()
        self._intent_classifier = intent_classifier
        self.workflow_engine = workflow_engine or WorkflowEngine()
        self.audit_logger = audit_logger or AuditLogger()
        self.policy_engine = policy_engine or PolicyEngine()
        self.permission_engine = permission_engine or PermissionEngine()
        self.action_gate = action_gate or ActionGate(
            self.permission_engine,
            self.policy_engine,
            self.audit_logger,
        )
        self.supervisor = supervisor or SupervisorAgent()
        self.supervisor_bridge = supervisor_bridge or SupervisorEventBridge(
            event_bus,
            self.supervisor,
        )
        if not supervisor_bridge:
            self.supervisor_bridge.attach()
        self._phase_log: list[OrchestratorPhase] = []

    async def process_message(self, input_data: ProcessMessageInput) -> OrchestratorResult:
        """Exécute le pipeline complet sur un message utilisateur."""
        self._phase_log = []
        events_emitted: list[str] = []
        correlation_id = input_data.trace.correlation_id

        self._ensure_session_context(input_data)
        self.context_engine.record_turn(input_data.session_id, "user", input_data.text)
        enriched_text, resolved_refs = self.context_engine.resolve_references(
            input_data.session_id,
            input_data.text,
        )
        tess_ctx = self.context_engine.assemble(input_data.session_id)

        # ── UNDERSTAND ──
        await self._emit_phase(OrchestratorPhase.UNDERSTAND, correlation_id, events_emitted)
        intent_result = await self._classify_intent(
            input_data.text,
            enriched_text=enriched_text,
        )
        intent = self._map_intent_result(intent_result, resolved_refs)

        routed: dict[str, AgentPlugin] = {}
        for agent_id in intent_result.required_agents:
            agent = self.agent_registry.get(agent_id)
            if agent:
                routed[agent_id] = agent
        if not routed:
            for agent in self.agent_registry.find_by_keyword(input_data.text):
                routed[agent.definition.agent_id] = agent
        if not routed:
            supervisor = self.agent_registry.get("supervisor-agent")
            if supervisor:
                routed[supervisor.definition.agent_id] = supervisor

        intent.suggested_agents = list(routed.keys()) or intent_result.required_agents

        intent_event = create_event_envelope(
            EventType.INTENT_CLASSIFIED,
            "tess-orchestrator",
            correlation_id,
            {**intent.model_dump(), "intent_type": intent_result.intent_type},
        )
        await self.event_bus.publish(intent_event)
        events_emitted.append(intent_event.event_id)

        # ── CONTEXT ──
        await self._emit_phase(OrchestratorPhase.CONTEXT, correlation_id, events_emitted)
        merged_context = self._build_merged_context(
            input_data,
            intent_result,
            tess_ctx,
            enriched_text,
            resolved_refs,
        )

        # ── RISK ──
        await self._emit_phase(OrchestratorPhase.RISK, correlation_id, events_emitted)
        priority = risk_to_priority(intent.risk_level)
        intent.requires_confirmation = intent.risk_level in (
            RiskLevel.CRITICAL,
            RiskLevel.HIGH,
        )
        mission_type = infer_mission_type(input_data.text)

        if mission_type.value == "FIRE_EMERGENCY":
            fire_event = create_event_envelope(
                EventType.FIRE_DETECTED,
                "tess-orchestrator",
                correlation_id,
                {"intent_id": intent.intent_id, "text": input_data.text},
                intent_event.event_id,
            )
            await self.event_bus.publish(fire_event)
            events_emitted.append(fire_event.event_id)

        # ── VERIFY ──
        await self._emit_phase(OrchestratorPhase.VERIFY, correlation_id, events_emitted)
        user_roles = self._resolve_user_roles(input_data)
        policy = self._evaluate_policy(intent, list(routed.keys()), input_data, user_roles)

        policy_event = create_event_envelope(
            EventType.POLICY_EVALUATED,
            "tess-orchestrator",
            correlation_id,
            policy.model_dump(),
            intent_event.event_id,
        )
        await self.event_bus.publish(policy_event)
        events_emitted.append(policy_event.event_id)

        if not policy.allowed:
            return OrchestratorResult(
                intent=intent,
                mission_id="",
                routed_agents=[],
                policy=policy,
                events_emitted=events_emitted,
                phases_completed=list(self._phase_log),
                report={"status": "DENIED", "reason": policy.reason},
            )

        agent_ids = list(routed.keys()) or intent_result.required_agents
        routed_agents = [
            AgentRouteResult(
                agent_id=aid,
                confidence=intent.confidence if idx == 0 else 0.75,
                reason=(
                    f"Workflow {intent_result.suggested_workflow}"
                    if intent_result.suggested_workflow
                    else (
                        f"Routé vers {routed[aid].definition.name}"
                        if aid in routed
                        else f"Agent requis: {aid}"
                    )
                ),
            )
            for idx, aid in enumerate(agent_ids)
        ]

        # ── PLAN ──
        await self._emit_phase(OrchestratorPhase.PLAN, correlation_id, events_emitted)
        mission = await self.mission_system.create(
            CreateMissionInput(
                title=f"Mission {mission_type.value}",
                description=input_data.text,
                type=mission_type,
                priority=priority,
                user_id=input_data.user_id,
                intent_id=intent.intent_id,
                agents=agent_ids,
                context=merged_context,
                trace=input_data.trace,
            )
        )
        events_emitted.append(mission.events[-1].event_id if mission.events else "")

        plan = self.planning_agent.build_plan(
            mission_id=mission.mission_id,
            intent=input_data.text,
            mission_type=mission_type,
            agents=agent_ids,
            priority=priority,
        )

        for task in plan.tasks:
            await self.mission_system.add_task(mission.mission_id, task)

        await self.mission_system.update_status(mission.mission_id, MissionStatus.PLANNED)
        self.context_engine.bind_mission(
            input_data.session_id,
            mission.mission_id,
            mission.title,
            priority.value,
        )

        # ── ORCHESTRATE ──
        await self._emit_phase(OrchestratorPhase.ORCHESTRATE, correlation_id, events_emitted)
        await self.mission_system.update_status(mission.mission_id, MissionStatus.RUNNING)

        workflow_execution: WorkflowExecution | None = None
        if intent_result.suggested_workflow:
            workflow_execution = await self._execute_workflow(
                intent_result,
                mission.mission_id,
                input_data,
                merged_context,
                correlation_id,
            )
            execution_results = [
                {
                    "step_id": step_id,
                    "success": result.status.value in ("SUCCESS", "SKIPPED", "WAITING_APPROVAL"),
                    "output": result.output,
                    "error": result.error,
                }
                for step_id, result in workflow_execution.step_results.items()
            ]
        else:
            execution_results = await self._execute_plan(
                mission.mission_id,
                plan,
                input_data,
                correlation_id,
                events_emitted,
                domain=intent.classified_domain,
                user_roles=user_roles,
            )

        # ── SUPERVISE ──
        await self._emit_phase(OrchestratorPhase.SUPERVISE, correlation_id, events_emitted)
        supervisor_decisions = await self.supervisor_bridge.check_stale_and_publish(
            correlation_id
        )
        final_status = await self.supervise_async(
            mission.mission_id,
            supervisor_decisions=supervisor_decisions,
            workflow_execution=workflow_execution,
        )

        # ── REPORT ──
        await self._emit_phase(OrchestratorPhase.REPORT, correlation_id, events_emitted)
        report = {
            "status": final_status.value,
            "mission_id": mission.mission_id,
            "tasks_executed": len(execution_results),
            "plan_rationale": plan.rationale,
            "parallel_groups": plan.parallel_groups,
            "workflow_id": intent_result.suggested_workflow,
            "workflow_status": workflow_execution.status if workflow_execution else None,
            "resolved_references": [r.model_dump() for r in resolved_refs],
            "enriched_text": enriched_text,
            "execution_results": execution_results,
        }

        updated_mission = self.mission_system.get(mission.mission_id)
        if updated_mission:
            mission = updated_mission

        return OrchestratorResult(
            intent=intent,
            mission_id=mission.mission_id,
            routed_agents=routed_agents,
            policy=policy,
            events_emitted=events_emitted,
            phases_completed=list(self._phase_log),
            report=report,
        )

    async def _execute_plan(
        self,
        mission_id: str,
        plan: ExecutionPlan,
        input_data: ProcessMessageInput,
        correlation_id: str,
        events_emitted: list[str],
        *,
        domain: str,
        user_roles: frozenset[str],
    ) -> list[dict[str, Any]]:
        """Exécute le graphe de tâches par vagues parallèles."""
        results: list[dict[str, Any]] = []
        # Le MissionSystem conserve les mêmes objets Pydantic et peut mettre
        # à jour leur statut pendant l'observabilité. Le graphe d'exécution
        # travaille sur un snapshot indépendant pour ne jamais considérer une
        # tâche comme déjà terminée avant sa délégation réelle.
        graph = TaskGraph([task.model_copy(deep=True) for task in plan.tasks])

        while not graph.all_completed():
            ready_tasks = graph.get_ready_tasks()
            if not ready_tasks:
                break

            wave_results = await asyncio.gather(
                *(
                    self._execute_task(
                        task,
                        mission_id,
                        input_data,
                        correlation_id,
                        events_emitted,
                        domain=domain,
                        user_roles=user_roles,
                    )
                    for task in ready_tasks
                )
            )

            for task, result in zip(ready_tasks, wave_results):
                if result.get("waiting_user"):
                    await self.mission_system.update_task(
                        mission_id,
                        task.task_id,
                        status=ExecutionStatus.WAITING_APPROVAL,
                        result=result.get("output"),
                    )
                    await self.mission_system.update_status(
                        mission_id, MissionStatus.WAITING_HUMAN
                    )
                    results.append(result)
                    return results
                if result.get("success"):
                    graph.mark_completed(task.task_id, result.get("output"))
                    await self.mission_system.update_task(
                        mission_id,
                        task.task_id,
                        status=ExecutionStatus.SUCCESS,
                        result=result.get("output"),
                    )
                else:
                    graph.mark_failed(task.task_id, result.get("error", "unknown"))
                    await self.mission_system.update_task(
                        mission_id,
                        task.task_id,
                        status=ExecutionStatus.FAILED,
                        error=result.get("error"),
                    )
                results.append(result)

        return results

    async def _execute_task(
        self,
        task: MissionTask,
        mission_id: str,
        input_data: ProcessMessageInput,
        correlation_id: str,
        events_emitted: list[str],
        *,
        domain: str,
        user_roles: frozenset[str],
    ) -> dict[str, Any]:
        """Exécute une tâche via l'Agent Communication Bus et le plugin agent."""
        # ── Permission + Policy avant délégation ──
        user = build_user_principal(
            user_id=input_data.user_id,
            mission_id=mission_id,
            context=input_data.context,
        )
        perm_action = build_delegation_permission(
            agent_id=task.assigned_agent,
            capability=task.capability,
            domain=domain,
        )
        policy_ctx = build_policy_context(
            action=perm_action.action,
            agent_id=task.assigned_agent,
            user_id=input_data.user_id,
            user_roles=user_roles,
            domain=domain,
            capability=task.capability,
            risk_level=_classify_risk(input_data.text),
        )

        gate = await self.action_gate.authorize(
            user=user,
            permission_action=perm_action,
            policy_context=policy_ctx,
            where="core/orchestrator/delegate",
            why=f"Délégation tâche {task.task_id} → {task.assigned_agent}",
            request_id=input_data.trace.request_id,
            correlation_id=correlation_id,
        )

        if not gate.allowed:
            error = f"Autorisation refusée: {gate.reason}"
            await self.audit_logger.log_action(
                who=f"user:{input_data.user_id}",
                what=task.capability,
                where="core/orchestrator/delegate",
                why=error,
                which_agent=task.assigned_agent,
                which_tool=task.capability,
                result=AuditResult.DENIED,
                request_id=input_data.trace.request_id,
                correlation_id=correlation_id,
                mission_id=mission_id,
            )
            await self._emit_agent_result(
                task,
                mission_id,
                correlation_id,
                events_emitted,
                success=False,
                error=error,
                capability=task.capability,
            )
            return {"task_id": task.task_id, "success": False, "error": error}

        agent_health = self.supervisor.get_agent_health(task.assigned_agent)
        if agent_health.value in {"LOOP_DETECTED", "ERROR_STORM", "OFFLINE"}:
            error = f"Agent {task.assigned_agent} indisponible ({agent_health.value})"
            await self.audit_logger.log_action(
                who=f"user:{input_data.user_id}",
                what=task.capability,
                where="core/orchestrator/delegate",
                why=error,
                which_agent=task.assigned_agent,
                which_tool=task.capability,
                result=AuditResult.DENIED,
                request_id=input_data.trace.request_id,
                correlation_id=correlation_id,
                mission_id=mission_id,
            )
            await self._emit_agent_result(
                task,
                mission_id,
                correlation_id,
                events_emitted,
                success=False,
                error=error,
                capability=task.capability,
            )
            return {"task_id": task.task_id, "success": False, "error": error}

        task_event = create_event_envelope(
            EventType.AGENT_TASK,
            "tess-orchestrator",
            correlation_id,
            {
                "mission_id": mission_id,
                "task_id": task.task_id,
                "agent_id": task.assigned_agent,
                "capability": task.capability,
            },
        )
        await self.event_bus.publish(task_event)
        events_emitted.append(task_event.event_id)

        await self.agent_bus.send_task(
            from_agent="tess-orchestrator",
            to_agent=task.assigned_agent,
            mission_id=mission_id,
            task_id=task.task_id,
            payload={"capability": task.capability, "input": task.input},
            priority=task.priority,
            correlation_id=correlation_id,
        )

        agent = self.agent_registry.get(task.assigned_agent)
        if agent is None:
            error = f"Agent indisponible: {task.assigned_agent}"
            await self._emit_agent_result(
                task, mission_id, correlation_id, events_emitted,
                success=False, error=error, capability=task.capability,
            )
            await self.audit_logger.log_action(
                who=f"user:{input_data.user_id}",
                what=task.capability,
                where="core/orchestrator/execute",
                why=error,
                which_agent=task.assigned_agent,
                which_tool=task.capability,
                result=AuditResult.FAILED,
                request_id=input_data.trace.request_id,
                correlation_id=correlation_id,
                mission_id=mission_id,
            )
            return {"task_id": task.task_id, "success": False, "error": error}

        try:
            bind_tool_registry = getattr(agent, "bind_tool_registry", None)
            if callable(bind_tool_registry) and self.tool_registry is not None:
                bind_tool_registry(self.tool_registry)
            handle_input = AgentHandleInput(
                intent=input_data.text,
                context={
                    **input_data.context,
                    **task.input,
                    "capability": task.capability,
                    "mission_type": task.input.get("mission_type", "GENERAL"),
                    "user_id": input_data.user_id,
                    "user_permissions": input_data.context.get(
                        "permissions", input_data.context.get("user_permissions", [])
                    ),
                    "correlation_id": correlation_id,
                    "_authorization": input_data.authorization,
                },
                mission_id=mission_id,
                task_id=task.task_id,
            )
            agent_result = await agent.handle(handle_input)
            nested_result = (agent_result.output or {}).get("sub_result", {})
            nested_status = nested_result.get("status") if isinstance(nested_result, dict) else None
            success = agent_result.status in ("ACCEPTED", "COMPLETED", "DELEGATED") and nested_status != "WAITING_USER"
            waiting_user = agent_result.status == "WAITING_USER" or nested_status == "WAITING_USER"

            await self._emit_agent_result(
                task,
                mission_id,
                correlation_id,
                events_emitted,
                success=success,
                output=agent_result.output,
                error=None if success else agent_result.message,
                capability=task.capability,
            )

            await self.audit_logger.log_action(
                who=f"user:{input_data.user_id}",
                what=task.capability,
                where="core/orchestrator/execute",
                why=f"Exécution tâche {task.task_id}",
                which_agent=task.assigned_agent,
                which_tool=task.capability,
                result=AuditResult.SUCCESS if success else AuditResult.FAILED,
                request_id=input_data.trace.request_id,
                correlation_id=correlation_id,
                mission_id=mission_id,
                metadata={"message": agent_result.message, "status": agent_result.status},
            )

            await self.agent_bus.send_result(
                from_agent=task.assigned_agent,
                to_agent="tess-orchestrator",
                mission_id=mission_id,
                task_id=task.task_id,
                payload=agent_result.model_dump(),
                correlation_id=correlation_id,
            )

            return {
                "task_id": task.task_id,
                "agent_id": task.assigned_agent,
                "success": success,
                "waiting_user": waiting_user,
                "output": agent_result.output,
                "message": agent_result.message,
            }
        except Exception as exc:
            logger.exception("Task execution failed: %s", task.task_id)
            await self._emit_agent_result(
                task, mission_id, correlation_id, events_emitted,
                success=False, error=str(exc), capability=task.capability,
            )
            await self.audit_logger.log_action(
                who=f"user:{input_data.user_id}",
                what=task.capability,
                where="core/orchestrator/execute",
                why=f"Exception tâche {task.task_id}",
                which_agent=task.assigned_agent,
                which_tool=task.capability,
                result=AuditResult.FAILED,
                request_id=input_data.trace.request_id,
                correlation_id=correlation_id,
                mission_id=mission_id,
                metadata={"error": str(exc)},
            )
            return {"task_id": task.task_id, "success": False, "error": str(exc)}

    async def _emit_agent_result(
        self,
        task: MissionTask,
        mission_id: str,
        correlation_id: str,
        events_emitted: list[str],
        *,
        success: bool,
        output: dict[str, Any] | None = None,
        error: str | None = None,
        capability: str | None = None,
    ) -> None:
        result_event = create_event_envelope(
            EventType.AGENT_RESULT,
            task.assigned_agent,
            correlation_id,
            {
                "mission_id": mission_id,
                "task_id": task.task_id,
                "success": success,
                "output": output or {},
                "error": error,
                "capability": capability or task.capability,
            },
        )
        await self.event_bus.publish(result_event)
        events_emitted.append(result_event.event_id)

    async def supervise_async(
        self,
        mission_id: str,
        *,
        supervisor_decisions: list | None = None,
        workflow_execution: WorkflowExecution | None = None,
    ) -> MissionStatus:
        """Supervise l'état final de la mission."""
        current_mission = self.mission_system.get(mission_id)
        if current_mission and current_mission.status == MissionStatus.WAITING_HUMAN:
            return MissionStatus.WAITING_HUMAN
        if supervisor_decisions:
            for decision in supervisor_decisions:
                if decision.action == SupervisorAction.HUMAN_ESCALATION:
                    await self.mission_system.update_status(
                        mission_id, MissionStatus.WAITING_HUMAN
                    )
                    return MissionStatus.WAITING_HUMAN

        if workflow_execution is not None:
            status_map = {
                "COMPLETED": MissionStatus.COMPLETED,
                "FAILED": MissionStatus.FAILED,
                "RUNNING": MissionStatus.RUNNING,
            }
            final = status_map.get(workflow_execution.status, MissionStatus.RUNNING)
            await self.mission_system.update_status(mission_id, final)
            return final

        graph = self.mission_system.get_task_graph(mission_id)
        if graph is None:
            await self.mission_system.update_status(mission_id, MissionStatus.FAILED)
            return MissionStatus.FAILED

        if graph.has_failures():
            await self.mission_system.update_status(mission_id, MissionStatus.FAILED)
            return MissionStatus.FAILED

        if graph.all_completed():
            await self.mission_system.update_status(mission_id, MissionStatus.COMPLETED)
            return MissionStatus.COMPLETED

        return MissionStatus.RUNNING

    async def health(self) -> dict[str, Any]:
        """Santé orchestrateur — agents et workflows."""
        return {
            "status": "ONLINE",
            "agents_registered": len(self.agent_registry.list_definitions()),
            "agents_available": len(self.agent_registry.list_available()),
            "workflows": self.workflow_engine.list_workflows(),
        }

    def _ensure_session_context(self, input_data: ProcessMessageInput) -> None:
        session_id = input_data.session_id
        if self.context_engine.get(session_id) is None:
            permissions = list(
                input_data.context.get(
                    "permissions",
                    ["location:read", "notification:send"],
                )
            )
            self.context_engine.create_default(
                session_id,
                input_data.user_id,
                permissions=permissions,
            )

        if "latitude" in input_data.context and "longitude" in input_data.context:
            self.context_engine.update_position(
                session_id,
                latitude=float(input_data.context["latitude"]),
                longitude=float(input_data.context["longitude"]),
                accuracy_m=input_data.context.get("accuracy_m"),
            )

        if "displayed_destination" in input_data.context:
            self.context_engine.update_screen(
                session_id,
                displayed_destination=input_data.context["displayed_destination"],
            )

        if "displayed_entity" in input_data.context:
            self.context_engine.update_screen(
                session_id,
                displayed_entity=input_data.context["displayed_entity"],
            )

    async def _classify_intent(
        self,
        text: str,
        *,
        enriched_text: str,
    ) -> IntentResult:
        """Classifie l'intent — LLM si TESS_AI_ENRICH_INTENT + clé API, sinon heuristique."""
        if self._intent_classifier is not None:
            return await self._intent_classifier.classify(text, resolved_text=enriched_text)
        return self.intent_engine.classify(text, resolved_text=enriched_text)

    @staticmethod
    def _map_intent_result(
        intent_result: IntentResult,
        resolved_refs: list,
    ) -> Intent:
        return Intent(
            intent_id=intent_result.intent_id,
            raw_text=intent_result.raw_text,
            classified_domain=intent_result.classified_domain,
            confidence=intent_result.confidence,
            risk_level=intent_result.risk_level,
            requires_confirmation=intent_result.requires_confirmation,
            suggested_agents=intent_result.required_agents,
            entities={
                "intent_type": intent_result.intent_type,
                "severity": intent_result.severity.value,
                "suggested_workflow": intent_result.suggested_workflow,
                "resolved_references": [r.model_dump() for r in resolved_refs],
            },
        )

    def _build_merged_context(
        self,
        input_data: ProcessMessageInput,
        intent_result: IntentResult,
        tess_ctx: Any,
        enriched_text: str,
        resolved_refs: list,
    ) -> dict[str, Any]:
        permissions = (
            list(tess_ctx.permissions)
            if tess_ctx is not None
            else list(input_data.context.get("permissions", ["location:read"]))
        )
        merged: dict[str, Any] = {
            **input_data.context,
            "session_id": input_data.session_id,
            "user_id": input_data.user_id,
            "domain": intent_result.classified_domain,
            "permissions": permissions,
            "intent": intent_result.model_dump(),
            "text": input_data.text,
            "enriched_text": enriched_text,
            "resolved_references": [r.model_dump() for r in resolved_refs],
        }
        if tess_ctx and tess_ctx.geo:
            merged["city"] = tess_ctx.geo.city
            if tess_ctx.geo.latitude is not None:
                merged["lat"] = tess_ctx.geo.latitude
                merged["lon"] = tess_ctx.geo.longitude
            if tess_ctx.geo.metadata.get("local_graph_node"):
                merged["local_graph_node"] = tess_ctx.geo.metadata["local_graph_node"]
        if tess_ctx and tess_ctx.screen.displayed_destination:
            merged["destination"] = tess_ctx.screen.displayed_destination
        return merged

    async def _execute_workflow(
        self,
        intent_result: IntentResult,
        mission_id: str,
        input_data: ProcessMessageInput,
        merged_context: dict[str, Any],
        correlation_id: str,
    ) -> WorkflowExecution:
        workflow_id = intent_result.suggested_workflow
        if workflow_id is None:
            raise ValueError("Workflow requis mais non suggéré par IntentEngine")

        user_roles = self._resolve_user_roles(input_data)
        domain = intent_result.classified_domain
        base_handler = self.workflow_engine._agent_handler
        self.workflow_engine._agent_handler = self._wrap_workflow_handler(
            base_handler,
            input_data=input_data,
            correlation_id=correlation_id,
            mission_id=mission_id,
            domain=domain,
            user_roles=user_roles,
        )

        wf_ctx = {
            **merged_context,
            "mission_id": mission_id,
            "correlation_id": correlation_id,
            "workflow_id": workflow_id,
            "symptoms": input_data.context.get("symptoms", []),
            "auto_confirm": input_data.context.get("auto_confirm", False),
        }
        auto_confirm = bool(
            input_data.context.get("auto_confirm")
            or not intent_result.requires_confirmation
        )

        try:
            execution = await self.workflow_engine.execute(
                workflow_id,
                wf_ctx,
                auto_confirm=auto_confirm,
            )
        finally:
            self.workflow_engine._agent_handler = base_handler

        self._persist_workflow_to_mission_memory(
            mission_id,
            input_data.user_id,
            execution,
        )

        wf_event = create_event_envelope(
            EventType.AGENT_RESULT,
            "tess-orchestrator",
            correlation_id,
            {
                "mission_id": mission_id,
                "workflow_id": workflow_id,
                "status": execution.status,
                "steps": list(execution.step_results.keys()),
            },
        )
        await self.event_bus.publish(wf_event)
        return execution

    def _wrap_workflow_handler(
        self,
        base_handler: Any,
        *,
        input_data: ProcessMessageInput,
        correlation_id: str,
        mission_id: str,
        domain: str,
        user_roles: frozenset[str],
    ) -> Any:
        """Enveloppe le handler workflow avec Permission, Policy, Audit et Event Bus."""

        def secured_handler(agent_id: str, action: str, ctx: dict[str, Any]) -> dict[str, Any]:
            loop = asyncio.new_event_loop()
            try:
                user = build_user_principal(
                    user_id=input_data.user_id,
                    mission_id=mission_id,
                    context=input_data.context,
                )
                perm_action = build_delegation_permission(
                    agent_id=agent_id,
                    capability=action,
                    domain=domain,
                )
                policy_ctx = build_policy_context(
                    action=perm_action.action,
                    agent_id=agent_id,
                    user_id=input_data.user_id,
                    user_roles=user_roles,
                    domain=domain,
                    capability=action,
                    risk_level=_classify_risk(input_data.text),
                )
                gate = loop.run_until_complete(
                    self.action_gate.authorize(
                        user=user,
                        permission_action=perm_action,
                        policy_context=policy_ctx,
                        where="core/orchestrator/workflow",
                        why=f"Workflow step {action} → {agent_id}",
                        request_id=input_data.trace.request_id,
                        correlation_id=correlation_id,
                    )
                )
                if not gate.allowed:
                    raise RuntimeError(gate.reason)

                task_event = create_event_envelope(
                    EventType.AGENT_TASK,
                    "tess-orchestrator",
                    correlation_id,
                    {
                        "mission_id": mission_id,
                        "agent_id": agent_id,
                        "capability": action,
                        "workflow": ctx.get("workflow_id"),
                    },
                )
                loop.run_until_complete(self.event_bus.publish(task_event))

                result = base_handler(agent_id, action, ctx)

                loop.run_until_complete(
                    self.audit_logger.log_action(
                        who=f"user:{input_data.user_id}",
                        what=action,
                        where="core/orchestrator/workflow",
                        why=f"Exécution workflow {ctx.get('workflow_id')}",
                        which_agent=agent_id,
                        which_tool=action,
                        result=AuditResult.SUCCESS,
                        request_id=input_data.trace.request_id,
                        correlation_id=correlation_id,
                        mission_id=mission_id,
                    )
                )
                result_event = create_event_envelope(
                    EventType.AGENT_RESULT,
                    agent_id,
                    correlation_id,
                    {
                        "mission_id": mission_id,
                        "success": True,
                        "capability": action,
                        "output": result,
                    },
                )
                loop.run_until_complete(self.event_bus.publish(result_event))
                return result
            except Exception as exc:
                loop.run_until_complete(
                    self.audit_logger.log_action(
                        who=f"user:{input_data.user_id}",
                        what=action,
                        where="core/orchestrator/workflow",
                        why=str(exc),
                        which_agent=agent_id,
                        which_tool=action,
                        result=AuditResult.FAILED,
                        request_id=input_data.trace.request_id,
                        correlation_id=correlation_id,
                        mission_id=mission_id,
                    )
                )
                raise
            finally:
                loop.close()

        return secured_handler

    def _persist_workflow_to_mission_memory(
        self,
        mission_id: str,
        user_id: str,
        execution: WorkflowExecution,
    ) -> None:
        self.memory.mission.set_mission_state(
            mission_id,
            {
                "workflow_id": execution.workflow_id,
                "execution_id": execution.execution_id,
                "status": execution.status,
                "levels_executed": execution.levels_executed,
                "started_at": execution.started_at,
                "completed_at": execution.completed_at,
            },
        )
        self.memory.mission.register_active_mission(user_id, mission_id)
        for step_id, step_result in execution.step_results.items():
            self.memory.mission.set_step_result(
                mission_id,
                step_id,
                {
                    "status": step_result.status.value,
                    "agent": step_result.agent,
                    "action": step_result.action,
                    "output": step_result.output,
                    "error": step_result.error,
                },
            )

    def _resolve_user_roles(self, input_data: ProcessMessageInput) -> frozenset[str]:
        raw = input_data.context.get("roles", input_data.context.get("role", "user"))
        if isinstance(raw, str):
            return frozenset({raw})
        return frozenset(str(r) for r in raw)

    def _evaluate_policy(
        self,
        intent: Intent,
        agent_ids: list[str],
        input_data: ProcessMessageInput,
        user_roles: frozenset[str],
    ) -> PolicyDecision:
        """Évaluation policy intent — PolicyEngine + garde-fous bypass."""
        return evaluate_intent_policy(
            self.policy_engine,
            raw_text=intent.raw_text,
            domain=intent.classified_domain,
            agent_ids=agent_ids,
            user_id=input_data.user_id,
            user_roles=user_roles,
            risk_level=intent.risk_level,
        )

    async def _emit_phase(
        self,
        phase: OrchestratorPhase,
        correlation_id: str,
        events_emitted: list[str],
    ) -> None:
        self._phase_log.append(phase)
        event = create_event_envelope(
            EventType.ORCHESTRATOR_PHASE,
            "tess-orchestrator",
            correlation_id,
            {"phase": phase.value},
        )
        await self.event_bus.publish(event)
        events_emitted.append(event.event_id)


def create_tess_core(
    agent_registry: AgentRegistry | None = None,
    *,
    bootstrap_integrations: bool = True,
    tool_registry: InMemoryToolRegistry | None = None,
    workflow_agent_registry: InMemoryAgentRegistry | None = None,
    event_bus: AsyncEventBus | None = None,
) -> TessOrchestrator:
    """Factory — assemble le Core TESS avec dépendances par défaut."""
    from agents.base.registry import InMemoryAgentRegistry
    from core.registry.tool_registry import get_tool_registry

    tools = tool_registry
    if bootstrap_integrations:
        from core.registry.platform import bootstrap_platform

        platform = bootstrap_platform(tool_registry=tools)
        tools = platform.tool_registry
    elif tools is None:
        tools = get_tool_registry()

    bus = event_bus or AsyncEventBus()
    mission_system = MissionSystem(event_bus=bus)
    registry = agent_registry or AgentRegistry()
    planning_agent = PlanningAgent(registry)
    audit_logger = AuditLogger()
    policy_engine = PolicyEngine()
    permission_engine = PermissionEngine()
    action_gate = ActionGate(permission_engine, policy_engine, audit_logger)
    supervisor = SupervisorAgent()
    supervisor_bridge = SupervisorEventBridge(bus, supervisor)
    supervisor_bridge.attach()

    if registry.get(PlanningAgent.PLANNING_AGENT_ID) is None:
        registry.register(planning_agent)

    memory = MemorySystem()
    memory.geo.hydrate_from_local_graph()
    wf_registry: InMemoryAgentRegistry = bootstrap_workflow_agents(workflow_agent_registry)
    secure_agent_bus = SecureAgentBus()
    communication_bus = AgentCommunicationBus(secure_agent_bus)
    communication_bus.register_agents(
        [definition.id for definition in wf_registry.list_definitions()]
        + [definition.agent_id for definition in registry.list_definitions()]
    )
    workflow_engine = create_workflow_engine(
        wf_registry,
        tool_registry=tools,
        event_bus=bus,
        use_emergency_runners=True,
    )

    intent_engine = IntentEngine()
    intent_classifier = _create_intent_classifier(intent_engine)

    return TessOrchestrator(
        agent_registry=registry,
        mission_system=mission_system,
        event_bus=bus,
        agent_bus=communication_bus,
        planning_agent=planning_agent,
        action_gate=action_gate,
        audit_logger=audit_logger,
        policy_engine=policy_engine,
        permission_engine=permission_engine,
        supervisor=supervisor,
        supervisor_bridge=supervisor_bridge,
        memory=memory,
        context_engine=ContextEngine(memory),
        intent_engine=intent_engine,
        intent_classifier=intent_classifier,
        workflow_engine=workflow_engine,
        tool_registry=tools,
    )


def _create_intent_classifier(
    intent_engine: IntentEngine,
) -> Any | None:
    """Branche toujours la façade AI Gateway.

    Avec des credentials, le provider configuré est utilisé. Sans credentials,
    le provider heuristique reste explicitement signalé comme fallback dans les
    métadonnées du résultat, au lieu de désactiver silencieusement la façade.
    """
    from core.intelligence.config import get_ai_settings
    from core.intelligence.factory import create_llm_provider

    settings = get_ai_settings()
    from core.intelligence.agents.intent_classifier import IntentClassifierLLM

    return IntentClassifierLLM(
        intent_engine=intent_engine,
        llm=create_llm_provider(settings),
    )
