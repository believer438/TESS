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
import inspect
import logging
import time
from typing import Any

from pydantic import BaseModel, Field

from core.action_gate import ActionGate
from core.autonomy.gatekeeper import AutonomyGatekeeper
from core.autonomy.models import AutonomyBudget
from core.audit.logger import AuditLogger, AuditResult
from core.context.engine import ContextEngine
from core.events.bus import AsyncEventBus, EventType, create_event_envelope
from core.intent.engine import IntentEngine
from core.memory import MemorySystem
from core.mission.models import CreateMissionInput, MissionTask, MissionType
from core.mission.system import MissionSystem, risk_to_priority
from core.mission.task_graph import TaskGraph
from core.tasks.execution import TaskOutcomeUnknown, execute_with_timeout
from core.tasks.bindings import StepBinding, resolve_task_arguments
from core.tasks.reconciliation import TaskReconciler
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

from core.types.context_models import IntentResult, IntentSeverity
from core.intelligence.agents.planning import PlanningLLMAgent
from core.intelligence.base import LLMProvider
from core.intelligence.capabilities import build_capability_catalog
from core.intelligence.conversation_modes import conversation_profile
from core.integrations.connect import get_connect_service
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


def _mission_type_from_intent(intent_type: str) -> MissionType:
    """Mappe uniquement un contrat d'intention déjà validé vers une mission."""
    return {
        "report_emergency": MissionType.FIRE_EMERGENCY,
        "medical_request": MissionType.MEDICAL_ASSISTANCE,
        "report_abuse": MissionType.LEGAL_ASSISTANCE,
        "navigate": MissionType.NAVIGATION,
        "commerce_search": MissionType.COMMERCE,
        "banking_query": MissionType.BANKING,
        "home_control": MissionType.HOME_AUTOMATION,
        "traffic_query": MissionType.TRAFFIC,
        "call_contact": MissionType.COMMUNICATION,
    }.get(intent_type, MissionType.GENERAL)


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
        gatekeeper: AutonomyGatekeeper | None = None,
        autonomy_budget: AutonomyBudget | None = None,
        tool_registry: InMemoryToolRegistry | None = None,
        llm_planner: PlanningLLMAgent | None = None,
    ) -> None:
        self.agent_registry = agent_registry
        self.tool_registry = tool_registry
        self._llm_planner = llm_planner
        self.mission_system = mission_system
        self.task_reconciler = TaskReconciler(mission_system)
        self.event_bus = event_bus
        self._external_result_unsubscribe = event_bus.subscribe(
            EventType.TASK_EXTERNAL_RESULT_AVAILABLE,
            self._on_external_result_available,
        )
        self.agent_bus = agent_bus or AgentCommunicationBus()
        self.planning_agent = planning_agent or PlanningAgent(agent_registry)
        self.memory = memory or MemorySystem()
        self.context_engine = context_engine or ContextEngine(self.memory)
        # A registry-backed engine is mandatory by default. Without the live
        # registry, IntentEngine enables its legacy lexical classifier, which
        # would let a direct TessOrchestrator construction bypass the model
        # before semantic validation. The explicit dependency remains
        # injectable for isolated legacy tests and integrations.
        self.intent_engine = intent_engine or IntentEngine(agent_registry=agent_registry)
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
        self.gatekeeper = gatekeeper
        self.autonomy_budget = autonomy_budget or AutonomyBudget()
        self.supervisor_bridge = supervisor_bridge or SupervisorEventBridge(
            event_bus,
            self.supervisor,
        )
        if not supervisor_bridge:
            self.supervisor_bridge.attach()
        self._phase_log: list[OrchestratorPhase] = []

    async def _on_external_result_available(self, event: Any) -> None:
        """Réveille le vérificateur métier à partir d'un signal, jamais d'un résultat brut."""
        mission_id = event.payload.get("mission_id")
        task_id = event.payload.get("task_id")
        if not isinstance(mission_id, str) or not mission_id or not isinstance(task_id, str) or not task_id:
            return
        mission = self.mission_system.get(mission_id)
        if mission is None or mission.status != MissionStatus.WAITING_EXTERNAL_SERVICE:
            return
        task = next((item for item in mission.tasks if item.task_id == task_id), None)
        if task is None or task.status != ExecutionStatus.WAITING_EXTERNAL:
            return
        verification = await self.task_reconciler.reconcile(
            mission_id, task_id, user_id=mission.user_id,
        )
        logger.info(
            "External task reconciliation completed mission=%s task=%s status=%s correlation=%s",
            mission_id, task_id, verification.status.value, event.correlation_id,
        )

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
            input_data.user_id,
        )
        tess_ctx = self.context_engine.assemble(
            input_data.session_id, input_data.user_id
        )
        supplied_memory = input_data.context.get("relevant_memory") if isinstance(input_data.context, dict) else None
        # An empty preloaded list is not evidence that retrieval was decided
        # against: the semantic classifier still has to choose the source
        # after understanding the request. Non-empty input is authoritative
        # and avoids a duplicate lookup from the API facade.
        relevant_memory = list(supplied_memory) if isinstance(supplied_memory, list) and supplied_memory else []
        request_context = input_data.context.get("request_context", {}) if isinstance(input_data.context, dict) else {}
        profile = conversation_profile(request_context)
        pending_case = request_context.get("pending_case") if isinstance(request_context, dict) else None

        # Classify first through the cognitive gateway. No visible lifecycle
        # phase is emitted until the model has established that this is an
        # operational request. This keeps greetings and ordinary dialogue
        # direct instead of presenting a fabricated orchestration checklist.
        progress_callback = request_context.get("progress_callback") if isinstance(request_context, dict) else None
        alert_mode = bool(request_context.get("alert_mode"))
        intent_result = await self._classify_intent(
            input_data.text,
            enriched_text=enriched_text,
            alert_mode=alert_mode,
            user_id=input_data.user_id,
            pending_case=pending_case,
            force_model=bool(
                pending_case
                or request_context.get("analysis_mode")
                or request_context.get("long_thinking")
            ),
        )
        information_need = str(intent_result.metadata.get("information_need") or "none").casefold()
        if information_need in {"knowledge", "capability", "memory"}:
            # Les tours documentaires restent dans la voie conversationnelle,
            # mais leur récupération est une vraie étape du pipeline et doit
            # être visible par SSE/WebSocket lorsqu'un transport le demande.
            await self._emit_phase(
                OrchestratorPhase.CONTEXT,
                correlation_id,
                events_emitted,
                progress_callback,
            )
        if information_need == "capability":
            # The API facade may have preloaded a semantically similar chunk
            # before the classifier ran. That chunk is not authoritative for a
            # capability question and must not prevent the forced runtime
            # catalog from being added to the context.
            relevant_memory = await self._retrieve_relevant_memory(
                user_id=input_data.user_id,
                query=str(intent_result.metadata.get("information_query") or input_data.text),
                force_runtime_knowledge=True,
                knowledge_scope=str(intent_result.metadata.get("information_scope") or "none"),
            )
        elif information_need == "knowledge":
            # La façade API peut avoir préchargé une recherche sémantique
            # générale avant que le classifieur cognitif ne choisisse le
            # besoin et son scope. Cette liste ne remplace pas la recherche
            # canonique : une fois `identity`, `mission`, `architecture`, etc.
            # déterminé, le Core doit demander au RAG les preuves de ce scope.
            # Sinon une question sur TESS reçoit par erreur des documents de
            # déploiement ou d'architecture simplement parce qu'ils étaient
            # les premiers voisins vectoriels.
            relevant_memory = await self._retrieve_relevant_memory(
                user_id=input_data.user_id,
                query=str(intent_result.metadata.get("information_query") or input_data.text),
                force_runtime_knowledge=False,
                knowledge_scope=str(intent_result.metadata.get("information_scope") or "none"),
            )
        elif profile == "search" and not relevant_memory:
            await self._emit_phase(
                OrchestratorPhase.CONTEXT, correlation_id, events_emitted, progress_callback
            )
            relevant_memory = await self._retrieve_relevant_memory(
                user_id=input_data.user_id, query=input_data.text, top_k=5
            )
        guest_mode = bool(request_context.get("guest_mode")) or (
            input_data.user_id.startswith("guest_")
            or input_data.session_id.startswith("guest_")
        )
        guest_safety_intake = (
            guest_mode
            and intent_result.action_requested
            and (
                intent_result.classified_domain in {"emergency", "safety"}
                or intent_result.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}
            )
        )
        guest_blocked_action = (
            guest_mode
            and intent_result.action_requested
            and not guest_safety_intake
        )
        if guest_safety_intake:
            # L'invité peut décrire une urgence et TESS peut ouvrir un dossier
            # d'intake, mais le Core ne doit pas transformer ce premier message
            # en mission ou en appel. La demande éventuelle reste toutefois
            # dans l'état vérifié afin que le cerveau puisse suivre la capacité
            # demandée au tour suivant au lieu de l'effacer.
            intent_result = intent_result.model_copy(update={
                "intent_type": "clarification_required",
                "action_requested": intent_result.action_requested,
                "requested_action": intent_result.requested_action or "request_emergency_assistance",
                "requires_confirmation": False,
                "metadata": {
                    **intent_result.metadata,
                    "dialogue_state": "safety_intake",
                    "guest_safety_intake": True,
                },
            })
        # Un suivi d'un dossier NEEDS_INFORMATION reste attaché à l'action
        # initiale. Le LLM peut voir « Goma » et dériver vers la connaissance
        # locale ; il ne peut pas remplacer le contrat déjà établi du dossier.
        pending_action = (
            pending_case.get("requested_action")
            if isinstance(pending_case, dict)
            else None
        )
        if not pending_action and isinstance(pending_case, dict):
            # Compatibilité avec les brouillons créés avant la persistance de
            # ``requested_action`` dans les métadonnées du dossier.
            draft = str(pending_case.get("draft_text") or "").lower()
            if any(term in draft for term in ("appelle", "appeler", "téléphone", "telephone")):
                pending_action = "call_contact"
        if (
            pending_action
            and intent_result.intent_type != "clarification_required"
            and bool(request_context.get("confirmed"))
        ):
            pending_domain = (
                "communication"
                if pending_action == "call_contact"
                else str(pending_case.get("domain") or intent_result.classified_domain)
            )
            pending_agents = ["call-agent"] if pending_action == "call_contact" else intent_result.required_agents
            intent_result = intent_result.model_copy(update={
                "intent_type": pending_action,
                "classified_domain": pending_domain,
                "required_agents": pending_agents,
                "suggested_workflow": None,
                "action_requested": True,
                "requested_action": pending_action,
                "requires_confirmation": True,
                "metadata": {
                    **intent_result.metadata,
                    "resumed_case_id": pending_case.get("case_id"),
                    "resumed_action": pending_action,
                },
            })
        intent = self._map_intent_result(intent_result, resolved_refs)

        routed: dict[str, AgentPlugin] = {}
        for agent_id in intent_result.required_agents:
            agent = self.agent_registry.get(agent_id)
            if agent:
                routed[agent_id] = agent

        intent.suggested_agents = list(routed.keys()) or intent_result.required_agents

        intent_event = create_event_envelope(
            EventType.INTENT_CLASSIFIED,
            "tess-orchestrator",
            correlation_id,
            {**intent.model_dump(), "intent_type": intent_result.intent_type},
        )
        await self.event_bus.publish(intent_event)
        events_emitted.append(intent_event.event_id)

        if intent_result.intent_type == "general_query":
            user_roles = self._resolve_user_roles(input_data)
            policy = self._evaluate_policy(intent, list(routed.keys()), input_data, user_roles)
            if information_need in {"knowledge", "capability", "memory"}:
                await self._emit_phase(
                    OrchestratorPhase.REPORT,
                    correlation_id,
                    events_emitted,
                    progress_callback,
                )
            return OrchestratorResult(
                intent=intent,
                mission_id="",
                routed_agents=[],
                policy=policy,
                events_emitted=events_emitted,
                phases_completed=[],
                report={
                    "status": "CONVERSATIONAL",
                    "tasks_executed": 0,
                    "conversation": True,
                    "informational_question": bool(intent_result.metadata.get("informational_question")),
                    "informational_request": bool(intent_result.metadata.get("informational_request")),
                    "capability_question": bool(intent_result.metadata.get("capability_question")),
                    "information_need": information_need,
                    "information_scope": str(intent_result.metadata.get("information_scope") or "none"),
                    "relevant_memory": relevant_memory,
                },
            )

        # Operational requests expose the real pipeline only after the model
        # has selected that lane.
        await self._emit_phase(OrchestratorPhase.UNDERSTAND, correlation_id, events_emitted, progress_callback)

        # ── CONTEXT ──
        await self._emit_phase(OrchestratorPhase.CONTEXT, correlation_id, events_emitted, progress_callback)
        merged_context = self._build_merged_context(
            input_data,
            intent_result,
            tess_ctx,
            enriched_text,
            resolved_refs,
            relevant_memory,
        )

        # ── RISK ──
        await self._emit_phase(OrchestratorPhase.RISK, correlation_id, events_emitted, progress_callback)
        priority = risk_to_priority(intent.risk_level)
        intent.requires_confirmation = intent.risk_level in (
            RiskLevel.CRITICAL,
            RiskLevel.HIGH,
        )
        mission_type = _mission_type_from_intent(intent_result.intent_type)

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
        await self._emit_phase(OrchestratorPhase.VERIFY, correlation_id, events_emitted, progress_callback)
        user_roles = self._resolve_user_roles(input_data)
        policy = self._evaluate_policy(intent, list(routed.keys()), input_data, user_roles)
        if guest_blocked_action:
            policy = PolicyDecision(
                allowed=False,
                requires_confirmation=False,
                requires_authentication=False,
                requires_human_escalation=False,
                reason="Session invitée : cette action nécessite une connexion. Le chat reste disponible.",
                applied_policies=[*policy.applied_policies, "guest-no-operational-execution"],
            )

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

        # Un signalement incomplet reste un dossier de dialogue. Aucun agent,
        # workflow ou outil ne doit être mobilisé tant que TESS n'a pas obtenu
        # les informations minimales et la nature exacte de l'action voulue.
        if intent_result.intent_type == "clarification_required":
            case_id = f"case_{input_data.session_id[:8]}_{input_data.trace.request_id[:8]}"
            # Preserve the dialogue state selected by the cognitive
            # classifier. In particular, a concrete safety disclosure must
            # reach DialogueLLMAgent as ``safety_intake``; collapsing it into
            # the generic report state makes the model ask for vague details
            # instead of collecting location, immediate danger, exposed
            # people and the requested next step.
            clarification_state = (
                intent_result.metadata.get("dialogue_state")
                or ("alert_intake" if intent_result.metadata.get("alert_mode") else "awaiting_report_details")
            )
            return OrchestratorResult(
                intent=intent,
                mission_id="",
                routed_agents=[],
                policy=policy,
                events_emitted=events_emitted,
                phases_completed=list(self._phase_log),
                report={
                    "status": "NEEDS_INFORMATION",
                    "tasks_executed": 0,
                    "conversation": True,
                    "dialogue_state": clarification_state,
                    "missing_information": list(intent_result.missing_information),
                    "case": None if intent_result.metadata.get("case_required") is False else {
                        "case_id": case_id,
                        "type": "alert" if intent_result.metadata.get("alert_mode") else "incident",
                        "domain": intent_result.metadata.get("case_domain", intent_result.classified_domain),
                        "description": None,
                        "location": None,
                        "country": None,
                        "danger_immediate": None,
                        "requested_action": intent_result.metadata.get("requested_action"),
                        "status": "NEEDS_INFORMATION",
                        "next_question": None,
                        "draft_text": intent_result.metadata.get("draft_text", input_data.text),
                        "document_type": intent_result.metadata.get("document_type", "incident_report"),
                        "collected": {
                            "missing_information": list(intent_result.missing_information),
                            "action_requested": intent_result.action_requested,
                        },
                        "alert_mode": bool(intent_result.metadata.get("alert_mode")),
                    },
                },
            )

        # A real LLM decision must name a registered capability. There is no
        # keyword or generic-supervisor fallback in the production path: an
        # unavailable capability is reported honestly and never becomes an
        # empty or fictitious mission.
        if not routed:
            # A message that the LLM did not classify as an action must stay
            # in dialogue even when its wording is novel or the provider
            # returned an over-specific non-operational label. Missing
            # capabilities are an execution problem only after an action was
            # actually requested.
            if not intent_result.action_requested:
                return OrchestratorResult(
                    intent=intent,
                    mission_id="",
                    routed_agents=[],
                    policy=policy,
                    events_emitted=events_emitted,
                    phases_completed=list(self._phase_log),
                    report={
                        "status": "CONVERSATIONAL",
                        "tasks_executed": 0,
                        "conversation": True,
                        "informational_question": bool(intent_result.metadata.get("informational_question")),
                        "informational_request": bool(intent_result.metadata.get("informational_request")),
                        "capability_question": bool(intent_result.metadata.get("capability_question")) or (
                            str(intent_result.metadata.get("information_need") or "none").casefold()
                            == "capability"
                        ),
                    },
                )
            return OrchestratorResult(
                intent=intent,
                mission_id="",
                routed_agents=[],
                policy=policy,
                events_emitted=events_emitted,
                phases_completed=list(self._phase_log),
                report={
                    "status": "UNAVAILABLE",
                    "tasks_executed": 0,
                    "conversation": True,
                    "execution_results": [{
                        "success": False,
                        "status": "UNAVAILABLE",
                        "error": "Aucune capacité enregistrée et autorisée n'a été sélectionnée par le LLM.",
                    }],
                },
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
        await self._emit_phase(OrchestratorPhase.PLAN, correlation_id, events_emitted, progress_callback)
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

        plan, plan_source = await self._build_execution_plan(
            mission_id=mission.mission_id,
            intent=input_data.text,
            mission_type=mission_type,
            agents=agent_ids,
            priority=priority,
            context=merged_context,
        )

        if (
            intent_result.suggested_workflow
            and self.workflow_engine.get_workflow(intent_result.suggested_workflow) is None
        ):
            # Seul un workflow déclaré dans le registre peut remplacer le
            # plan cognitif. Rejeter la suggestion inconnue avant le contrôle
            # d'indisponibilité évite qu'elle ne fasse passer une mission vide.
            intent_result = intent_result.model_copy(update={"suggested_workflow": None})
            intent.entities["suggested_workflow"] = None

        # Le planificateur de secours ne fabrique plus de scénario métier.
        # Sans plan cognitif validé, arrêter ici est préférable à l’exécution
        # d’une étape devinée depuis le type de mission ou le texte brut.
        if not plan.tasks and not intent_result.suggested_workflow:
            await self.mission_system.update_status(
                mission.mission_id,
                MissionStatus.FAILED,
            )
            return OrchestratorResult(
                intent=intent,
                mission_id=mission.mission_id,
                routed_agents=routed_agents,
                policy=policy,
                events_emitted=events_emitted,
                phases_completed=list(self._phase_log),
                report={
                    "status": "UNAVAILABLE",
                    "tasks_executed": 0,
                    "plan_source": plan_source,
                    "reason": "Aucun plan LLM validé n’est disponible.",
                    "execution_results": [],
                },
            )

        await self.mission_system.add_tasks(mission.mission_id, plan.tasks)

        await self.mission_system.update_status(mission.mission_id, MissionStatus.PLANNED)
        self.context_engine.bind_mission(
            input_data.session_id,
            mission.mission_id,
            mission.title,
            priority.value,
        )

        # ── ORCHESTRATE ──
        await self._emit_phase(OrchestratorPhase.ORCHESTRATE, correlation_id, events_emitted, progress_callback)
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
                    # Only a real SUCCESS is success.  A skipped step or a
                    # pending confirmation must remain visible as incomplete.
                    "success": result.status.value == "SUCCESS",
                    "waiting_user": result.status.value == "WAITING_APPROVAL",
                    "output": result.output,
                    "error": result.error,
                    "status": result.status.value,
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
        await self._emit_phase(OrchestratorPhase.SUPERVISE, correlation_id, events_emitted, progress_callback)
        supervisor_decisions = await self.supervisor_bridge.check_stale_and_publish(
            correlation_id
        )
        final_status = await self.supervise_async(
            mission.mission_id,
            supervisor_decisions=supervisor_decisions,
            workflow_execution=workflow_execution,
        )

        # Une capacité peut signaler que son résultat est valide mais
        # incomplet. Dans ce seul cas, le modèle reçoit les résultats contrôlés
        # et peut proposer une étape supplémentaire. La boucle est bornée à un
        # passage, les capacités sont revalidées et aucune répétition
        # implicite d'une action déjà exécutée n'est autorisée.
        follow_up_plan_source = None
        if (
            workflow_execution is None
            and final_status == MissionStatus.COMPLETED
            and self._should_review_results(execution_results)
            and self._llm_planner is not None
        ):
            follow_up_plan = await self._build_follow_up_plan(
                mission_id=mission.mission_id,
                intent=input_data.text,
                agents=agent_ids,
                priority=priority,
                context=merged_context,
                execution_results=execution_results,
            )
            if follow_up_plan is not None:
                follow_up_plan_source = "llm_validated_follow_up"
                await self._emit_phase(
                    OrchestratorPhase.ORCHESTRATE,
                    correlation_id,
                    events_emitted,
                    progress_callback,
                )
                await self.mission_system.add_tasks(mission.mission_id, follow_up_plan.tasks)
                follow_up_results = await self._execute_plan(
                    mission.mission_id,
                    follow_up_plan,
                    input_data,
                    correlation_id,
                    events_emitted,
                    domain=intent.classified_domain,
                    user_roles=user_roles,
                )
                execution_results.extend(follow_up_results)
                await self._emit_phase(
                    OrchestratorPhase.SUPERVISE,
                    correlation_id,
                    events_emitted,
                    progress_callback,
                )
                supervisor_decisions = await self.supervisor_bridge.check_stale_and_publish(
                    correlation_id
                )
                final_status = await self.supervise_async(
                    mission.mission_id,
                    supervisor_decisions=supervisor_decisions,
                    workflow_execution=workflow_execution,
                )

        # ── REPORT ──
        await self._emit_phase(OrchestratorPhase.REPORT, correlation_id, events_emitted, progress_callback)
        report = {
            "status": final_status.value,
            "mission_id": mission.mission_id,
            "tasks_executed": len(execution_results),
            "plan_rationale": plan.rationale,
            "plan_source": plan_source,
            "follow_up_plan_source": follow_up_plan_source,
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

    @staticmethod
    def _should_review_results(results: list[dict[str, Any]]) -> bool:
        """N'ouvre pas une boucle LLM pour un résultat déjà complet."""
        for item in results:
            if not isinstance(item, dict) or item.get("success") is not True:
                continue
            output: Any = item.get("output")
            for _ in range(2):
                if not isinstance(output, dict):
                    break
                if output.get("needs_follow_up") is True or output.get("complete") is False:
                    return True
                if str(output.get("next_step") or "").strip():
                    return True
                output = output.get("sub_result")
        return False

    async def _build_follow_up_plan(
        self,
        *,
        mission_id: str,
        intent: str,
        agents: list[str],
        priority: Any,
        context: dict[str, Any],
        execution_results: list[dict[str, Any]],
    ) -> ExecutionPlan | None:
        """Transforme une demande de continuation en tâches autorisées."""
        if self._llm_planner is None:
            return None
        capabilities = {
            agent_id: sorted(set(self.agent_registry.get(agent_id).definition.tools))
            for agent_id in agents
            if self.agent_registry.get(agent_id) is not None
        }
        relevant_tools = self._relevant_tool_definitions(agents, capabilities)
        tool_ids = [tool.tool_id for tool in relevant_tools]
        review = await self._llm_planner.review_results(
            intent,
            executed_results=execution_results,
            available_agents=agents,
            available_tool_ids=tool_ids,
        )
        if review.sufficient or not review.steps:
            return None

        allowed_agents = set(agents)
        allowed_capabilities = {
            capability for values in capabilities.values() for capability in values
        } | set(tool_ids)
        executed_capabilities = {
            str(item.get("capability"))
            for item in execution_results
            if isinstance(item, dict) and item.get("capability")
        }
        tasks: list[MissionTask] = []
        for step in review.steps[:2]:
            agent_id = step.agent_hint or (agents[0] if agents else "")
            action = step.action.strip()
            if (
                not action
                or agent_id not in allowed_agents
                or action not in allowed_capabilities
                or action in executed_capabilities
            ):
                continue
            tasks.append(
                MissionTask(
                    mission_id=mission_id,
                    capability=action,
                    assigned_agent=agent_id,
                    dependencies=[],
                    priority=priority,
                    input={"intent": intent, "llm_step_id": step.step_id, "follow_up": True},
                )
            )
        if not tasks:
            return None
        return ExecutionPlan(
            plan_id=review.plan_id,
            mission_id=mission_id,
            tasks=tasks,
            parallel_groups=self.planning_agent._compute_parallel_groups(tasks),
            estimated_duration_seconds=sum(task.timeout_seconds for task in tasks),
            rationale=review.rationale or "Étape supplémentaire validée après contrôle du résultat",
        )

    def _relevant_tool_definitions(
        self,
        agents: list[str],
        capabilities: dict[str, list[str]],
    ) -> list[Any]:
        """Réduit le catalogue LLM aux outils des agents sélectionnés."""
        if self.tool_registry is None:
            return []
        selected_agents = set(agents)
        agent_capabilities = {
            capability for values in capabilities.values() for capability in values
        }
        capabilities_by_agent = {
            agent_id: set(values) for agent_id, values in capabilities.items()
        }
        relevant = []
        for tool in self.tool_registry.list():
            attached_agents = set(tool.agent_ids)
            selected_agent_declared_tool = any(
                tool.tool_id in capabilities_by_agent.get(agent_id, set())
                and (not attached_agents or agent_id in attached_agents)
                for agent_id in selected_agents
            )
            unattached_declared_tool = (
                not attached_agents and tool.tool_id in agent_capabilities
            )
            if selected_agent_declared_tool or unattached_declared_tool:
                relevant.append(tool)
        return relevant

    @staticmethod
    def _compact_planning_context(context: dict[str, Any]) -> dict[str, Any]:
        """Expose only active-case fields that can fill the current plan inputs."""
        request_context = context.get("request_context")
        pending_case = (
            request_context.get("pending_case")
            if isinstance(request_context, dict)
            else None
        )
        if not isinstance(pending_case, dict):
            return {}

        allowed_fields = (
            "case_id", "type", "domain", "description", "location", "country",
            "danger_immediate", "requested_action", "status", "document_type",
            "missing_information",
        )
        compact_case: dict[str, Any] = {}
        for key in allowed_fields:
            value = pending_case.get(key)
            if isinstance(value, str):
                compact_case[key] = value[:320]
            elif isinstance(value, bool):
                compact_case[key] = value
            elif isinstance(value, list) and key == "missing_information":
                compact_case[key] = [str(item)[:80] for item in value[:8]]
        return {"active_case": compact_case} if compact_case else {}

    async def _build_execution_plan(
        self,
        *,
        mission_id: str,
        intent: str,
        mission_type: Any,
        agents: list[str],
        priority: Any,
        context: dict[str, Any],
    ) -> tuple[ExecutionPlan, str]:
        """Build a structured LLM plan, then validate it against the registry."""
        local_plan = self.planning_agent.build_plan(
            mission_id=mission_id,
            intent=intent,
            mission_type=mission_type,
            agents=agents,
            priority=priority,
        )
        if self._llm_planner is None:
            return local_plan, "deterministic"

        # Le routage d’agents ne constitue pas encore un plan d’exécution.
        # Même une action simple doit être confirmée par le planificateur
        # cognitif : sinon le Core choisirait implicitement une étape depuis
        # l’agent ou le type de mission.
        priority_value = priority.value if hasattr(priority, "value") else str(priority)

        capabilities: dict[str, list[str]] = {}
        for agent_id in agents:
            agent = self.agent_registry.get(agent_id)
            if agent is not None:
                definition = agent.definition
                capabilities[agent_id] = sorted(set(definition.tools))
        # Le registre complet reste disponible au Core, mais le LLM ne doit
        # recevoir que les capacités liées aux agents retenus pour ce tour.
        # Sinon un modèle peut sélectionner un outil d'un autre domaine que
        # l'orchestrateur n'avait jamais validé pour cette demande.
        relevant_tools = self._relevant_tool_definitions(agents, capabilities)
        tool_ids = [tool.tool_id for tool in relevant_tools]
        tool_catalog = []
        if self.tool_registry is not None:
            runtime_catalog = build_capability_catalog(
                agent_registry=self.agent_registry,
                tool_registry=self.tool_registry,
                connect_service=get_connect_service(),
                user_id=str(context.get("user_id", "")),
            )
            runtime_tools = {
                str(item.get("id")): item
                for item in runtime_catalog.get("tools", [])
                if isinstance(item, dict)
            }
            tool_catalog = [
                {
                    "id": tool.tool_id,
                    "description": tool.description,
                    "agents": list(tool.agent_ids),
                    "permissions": list(tool.permissions),
                    "risk_level": str(tool.risk_level),
                    "confirmation_required": bool(tool.confirmation_required),
                    "input_schema": tool.input_schema,
                    "connector_status": runtime_tools.get(tool.tool_id, {}).get("connector_status", "UNAVAILABLE"),
                    "connector_mode": runtime_tools.get(tool.tool_id, {}).get("connector_mode", "UNCONFIGURED"),
                    "available_for_real_execution": runtime_tools.get(tool.tool_id, {}).get("available_for_real_execution", False),
                }
                for tool in relevant_tools
            ]
        try:
            llm_plan = await self._llm_planner.build_plan(
                intent,
                domain=str(context.get("domain", "general")),
                priority=priority_value,
                available_agents=agents,
                context={
                    "agent_capabilities": capabilities,
                    "available_tool_ids": tool_ids,
                    "tool_catalog": tool_catalog,
                    "active_context": self._compact_planning_context(context),
                },
            )
        except Exception as exc:  # noqa: BLE001 — planner boundary
            logger.warning("Plan LLM indisponible, fallback déterministe: %s", exc)
            return local_plan, "deterministic_fallback"

        allowed_agents = set(agents)
        allowed_capabilities = {
            capability for values in capabilities.values() for capability in values
        } | set(tool_ids)
        tasks = self._materialize_llm_tasks(
            mission_id=mission_id,
            intent=intent,
            priority=priority,
            steps=llm_plan.steps,
            allowed_agents=allowed_agents,
            allowed_capabilities=allowed_capabilities,
            default_agent=agents[0] if agents else "",
        )
        if not tasks:
            return local_plan, "deterministic_invalid_llm_plan"

        candidate = ExecutionPlan(
            plan_id=llm_plan.plan_id,
            mission_id=mission_id,
            tasks=tasks,
            parallel_groups=[],
            estimated_duration_seconds=sum(task.timeout_seconds for task in tasks),
            rationale=llm_plan.rationale or "Plan structuré par le LLM et validé par TESS",
        )
        candidate.parallel_groups = self.planning_agent._compute_parallel_groups(tasks)
        return candidate, "llm_validated"

    @staticmethod
    def _materialize_llm_tasks(
        *,
        mission_id: str,
        intent: str,
        priority: Any,
        steps: list[Any],
        allowed_agents: set[str],
        allowed_capabilities: set[str],
        default_agent: str,
    ) -> list[MissionTask] | None:
        """Transforme un plan LLM en tâches après validation des références.

        Le retour ``None`` signifie que le plan est invalide. Les dépendances
        sont résolues en deux passes afin de supporter les références vers des
        étapes déclarées plus loin et de rejeter toute référence inconnue au
        lieu de l'ignorer silencieusement.
        """
        accepted_steps: list[tuple[Any, str, str]] = []
        step_ids: set[str] = set()
        for step in steps:
            agent_id = step.agent_hint or default_agent
            action = step.action.strip()
            if not action or agent_id not in allowed_agents or action not in allowed_capabilities:
                return None
            if not step.step_id or step.step_id in step_ids:
                return None
            step_ids.add(step.step_id)
            accepted_steps.append((step, agent_id, action))

        if not accepted_steps:
            return None

        tasks: list[MissionTask] = []
        step_to_task_id: dict[str, str] = {}
        task_by_step: dict[str, MissionTask] = {}
        for step, agent_id, action in accepted_steps:
            task = MissionTask(
                mission_id=mission_id,
                capability=action,
                assigned_agent=agent_id,
                priority=priority,
                input={
                    "intent": intent,
                    "llm_step_id": step.step_id,
                    "tool_arguments": dict(getattr(step, "arguments", {}) or {}),
                },
            )
            tasks.append(task)
            step_to_task_id[step.step_id] = task.task_id
            task_by_step[step.step_id] = task

        for step, _, _ in accepted_steps:
            unknown_dependencies = [
                dependency for dependency in step.dependencies
                if dependency not in step_to_task_id
            ]
            if unknown_dependencies:
                logger.warning("Plan LLM rejeté: dépendances inconnues %s", unknown_dependencies)
                return None
            task_by_step[step.step_id].dependencies = [
                step_to_task_id[dependency] for dependency in step.dependencies
            ]
            bindings = {}
            for name, raw in step.argument_bindings.items():
                try:
                    binding = StepBinding.model_validate(raw)
                except ValueError:
                    return None
                if (not name or name in step.arguments or binding.step_id not in step.dependencies
                        or any(type(part) is int and part < 0 for part in binding.path)):
                    return None
                bindings[name] = {"task_id": step_to_task_id[binding.step_id], "path": binding.path}
            if bindings:
                task_by_step[step.step_id].input["argument_bindings"] = bindings
        try:
            TaskGraph(tasks)
        except ValueError as exc:
            logger.warning("Plan LLM rejeté : %s", exc)
            return None
        return tasks

    async def resume_reconciled_mission(
        self, mission_id: str, input_data: ProcessMessageInput, *, domain: str,
        user_roles: frozenset[str],
    ) -> dict[str, Any]:
        """Reprendre les tâches restantes après confirmation d'un résultat externe."""
        async with self.task_reconciler.mission_lock(mission_id):
            mission = self.mission_system.get_for_user(mission_id, input_data.user_id)
            if mission is None:
                raise LookupError("Mission introuvable")
            if mission.status != MissionStatus.PLANNED or not mission.context.get("_reconciled_tasks"):
                raise ValueError("Mission non prête à reprendre")
            if any(task.status not in {ExecutionStatus.SUCCESS, ExecutionStatus.PENDING} for task in mission.tasks):
                raise ValueError("Des tâches nécessitent encore une vérification")
            plan = ExecutionPlan(
                plan_id=f"resume_{mission_id}", mission_id=mission_id, tasks=mission.tasks,
                parallel_groups=self.planning_agent._compute_parallel_groups(mission.tasks),
                estimated_duration_seconds=sum(task.timeout_seconds for task in mission.tasks),
                rationale="Reprise après vérification métier",
            )
            current_input = input_data.model_copy(update={"text": mission.description})
            correlation_id = input_data.trace.correlation_id
            await self.mission_system.update_status(mission_id, MissionStatus.RUNNING)
            results = await self._execute_plan(
                mission_id, plan, current_input, correlation_id, [], domain=domain, user_roles=user_roles,
            )
            status = await self.supervise_async(mission_id)
            return {"mission_id": mission_id, "status": status.value, "execution_results": results}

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
        budget = getattr(self, "autonomy_budget", None) or AutonomyBudget()
        # Le MissionSystem conserve les mêmes objets Pydantic et peut mettre
        # à jour leur statut pendant l'observabilité. Le graphe d'exécution
        # travaille sur un snapshot indépendant pour ne jamais considérer une
        # tâche comme déjà terminée avant sa délégation réelle.
        graph = TaskGraph([task.model_copy(deep=True) for task in plan.tasks])

        async def fail_pending(error: str) -> None:
            for task in graph.tasks:
                if task.status != ExecutionStatus.PENDING:
                    continue
                graph.mark_failed(task.task_id, error)
                await self.mission_system.update_task(
                    mission_id,
                    task.task_id,
                    status=ExecutionStatus.FAILED,
                    error=error,
                )
                results.append({"success": False, "error": error, "task_id": task.task_id})
            await self.mission_system.update_status(mission_id, MissionStatus.FAILED)

        if len(plan.tasks) > budget.max_steps:
            await fail_pending("MISSION_STEP_BUDGET_EXCEEDED: budget max_steps dépassé")
            return results

        registry = getattr(self, "tool_registry", None)
        registered_tool_calls = (
            sum(registry.get(task.capability) is not None for task in plan.tasks)
            if registry is not None
            else 0
        )
        if registered_tool_calls > budget.max_external_calls:
            await fail_pending(
                "MISSION_TOOL_BUDGET_EXCEEDED: budget d'appels aux tools dépassé"
            )
            return results

        deadline = time.monotonic() + budget.max_runtime_seconds

        while not graph.all_completed():
            if time.monotonic() >= deadline:
                await fail_pending("MISSION_RUNTIME_BUDGET_EXCEEDED: durée maximale dépassée")
                break
            ready_tasks = graph.get_ready_tasks()
            if not ready_tasks:
                error = "DEADLOCKED_PLAN: dépendance inconnue ou cycle détecté"
                pending = [
                    task for task in graph.tasks
                    if task.status == ExecutionStatus.PENDING
                ]
                for task in pending:
                    graph.mark_failed(task.task_id, error)
                    await self.mission_system.update_task(
                        mission_id,
                        task.task_id,
                        status=ExecutionStatus.FAILED,
                        error=error,
                    )
                    results.append({
                        "success": False,
                        "error": error,
                        "task_id": task.task_id,
                    })
                await self.mission_system.update_status(mission_id, MissionStatus.FAILED)
                break

            ready_tasks = ready_tasks[:budget.max_parallel_steps]

            for task in ready_tasks:
                await self.mission_system.update_task(mission_id, task.task_id, status=ExecutionStatus.RUNNING)
            async def execute_ready(task: MissionTask) -> dict[str, Any]:
                try:
                    resolved = resolve_task_arguments(task, graph)
                except ValueError as exc:
                    return {"success": False, "task_id": task.task_id, "error": str(exc)}
                return await self._execute_task(
                    resolved, mission_id, input_data, correlation_id, events_emitted,
                    domain=domain, user_roles=user_roles, deadline=deadline,
                )

            wave_results = await asyncio.gather(*(execute_ready(task) for task in ready_tasks))

            waiting_for_user = False
            waiting_for_external = False
            for task, result in zip(ready_tasks, wave_results):
                if result.get("outcome_unknown"):
                    await self.mission_system.update_task(
                        mission_id, task.task_id, status=ExecutionStatus.WAITING_EXTERNAL,
                        error=result.get("error"),
                    )
                    waiting_for_external = True
                    results.append(result)
                    continue
                if result.get("waiting_user"):
                    await self.mission_system.update_task(
                        mission_id,
                        task.task_id,
                        status=ExecutionStatus.WAITING_APPROVAL,
                        result=result.get("output"),
                    )
                    waiting_for_user = True
                    results.append(result)
                    continue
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

            if waiting_for_external:
                await self.mission_system.update_status(mission_id, MissionStatus.WAITING_EXTERNAL_SERVICE)
                return results
            if waiting_for_user:
                await self.mission_system.update_status(mission_id, MissionStatus.WAITING_HUMAN)
                return results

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
        deadline: float | None = None,
    ) -> dict[str, Any]:
        """Exécute une tâche via l'Agent Communication Bus et le plugin agent."""
        if deadline is not None and time.monotonic() >= deadline:
            return {
                "task_id": task.task_id,
                "capability": task.capability,
                "success": False,
                "error": "MISSION_RUNTIME_BUDGET_EXCEEDED: durée maximale dépassée",
            }
        stop_reason = self.operator_stop_reason()
        if stop_reason:
            return await self._reject_for_operator_stop(
                task, mission_id, input_data, correlation_id, events_emitted, stop_reason
            )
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
            return {"task_id": task.task_id, "capability": task.capability, "success": False, "error": error}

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
            return {"task_id": task.task_id, "capability": task.capability, "success": False, "error": error}

        stop_reason = self.operator_stop_reason()
        if stop_reason:
            return await self._reject_for_operator_stop(
                task, mission_id, input_data, correlation_id, events_emitted, stop_reason
            )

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

        stop_reason = self.operator_stop_reason()
        if stop_reason:
            return await self._reject_for_operator_stop(
                task, mission_id, input_data, correlation_id, events_emitted, stop_reason
            )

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
            return {"task_id": task.task_id, "capability": task.capability, "success": False, "error": error}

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
                    "task_id": task.task_id,
                    "idempotency_key": f"{mission_id}:{task.task_id}",
                    "mission_type": task.input.get("mission_type", "GENERAL"),
                    "user_id": input_data.user_id,
                    # Session comes from the authenticated server-side input,
                    # not from model-proposed tool arguments.
                    "session_id": input_data.session_id,
                    "user_permissions": input_data.context.get(
                        "permissions", input_data.context.get("user_permissions", [])
                    ),
                    "correlation_id": correlation_id,
                    "_authorization": input_data.authorization,
                },
                mission_id=mission_id,
                task_id=task.task_id,
            )
            timeout_seconds = float(max(1, task.timeout_seconds))
            if deadline is not None:
                remaining_seconds = deadline - time.monotonic()
                if remaining_seconds <= 0:
                    return {
                        "task_id": task.task_id,
                        "capability": task.capability,
                        "success": False,
                        "outcome_unknown": True,
                        "error": "MISSION_RUNTIME_BUDGET_EXCEEDED: résultat de délégation incertain",
                    }
                timeout_seconds = min(timeout_seconds, remaining_seconds)
            agent_result = await execute_with_timeout(
                agent.handle(handle_input), timeout_seconds=timeout_seconds
            )
            nested_result = (agent_result.output or {}).get("sub_result", {})
            nested_status = nested_result.get("status") if isinstance(nested_result, dict) else None
            output = agent_result.output or {}
            output_status = str(output.get("status", "")).upper()
            nested_output = nested_result.get("output", {}) if isinstance(nested_result, dict) else {}
            nested_connector = nested_output.get("result", {}) if isinstance(nested_output, dict) else {}
            waiting_user = (
                agent_result.status == "WAITING_USER"
                or nested_status == "WAITING_USER"
                or output_status == "WAITING_APPROVAL"
                or output.get("requires_confirmation") is True
            )
            unverified = (
                output.get("stub") is True
                or output.get("mock") is True
                or output.get("verified") is False
                or output.get("executed") is False
                or output_status in {"NOT_EXECUTED", "UNAVAILABLE", "SIMULATED"}
                or nested_status in {"REJECTED", "FAILED"}
                or (
                    isinstance(nested_connector, dict)
                    and (
                        nested_connector.get("status") not in {None, "SUCCESS"}
                        or nested_connector.get("verified") is False
                        or nested_connector.get("mode") in {"MOCK", "SIMULATED"}
                    )
                )
            )
            success = (
                agent_result.status in ("ACCEPTED", "COMPLETED", "DELEGATED")
                and nested_status != "WAITING_USER"
                and not waiting_user
                and not unverified
            )
            execution_error = None
            if not success and not waiting_user:
                execution_error = (
                    "Agent non implémenté (stub)"
                    if output.get("stub") is True or output.get("mock") is True
                    else "Résultat non vérifié : aucune exécution réelle confirmée"
                    if unverified
                    else agent_result.message
                )

            await self._emit_agent_result(
                task,
                mission_id,
                correlation_id,
                events_emitted,
                success=success,
                output=agent_result.output,
                error=execution_error,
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
                "capability": task.capability,
                "agent_id": task.assigned_agent,
                "success": success,
                "waiting_user": waiting_user,
                "output": output,
                "message": agent_result.message,
                "error": execution_error,
            }
        except TaskOutcomeUnknown as exc:
            await self._emit_agent_result(
                task, mission_id, correlation_id, events_emitted,
                success=False, error=str(exc), capability=task.capability,
                output={"status": "WAITING_EXTERNAL", "outcome_unknown": True},
            )
            return {
                "task_id": task.task_id, "capability": task.capability,
                "success": False, "outcome_unknown": True, "error": str(exc),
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
            return {"task_id": task.task_id, "capability": task.capability, "success": False, "error": str(exc)}

    def operator_stop_reason(self) -> str | None:
        """Return the shared operator stop state used by the production executor."""
        if self.gatekeeper is None:
            return None
        if self.gatekeeper.lockdown:
            return self.gatekeeper.reason or "EMERGENCY_LOCKDOWN"
        if self.gatekeeper.state.value == "STOPPED":
            return self.gatekeeper.reason or "Arrêt opérateur actif"
        return None

    async def _reject_for_operator_stop(
        self,
        task: MissionTask,
        mission_id: str,
        input_data: ProcessMessageInput,
        correlation_id: str,
        events_emitted: list[str],
        reason: str,
    ) -> dict[str, Any]:
        error = f"Délégation bloquée par le contrôle opérateur: {reason}"
        await self.audit_logger.log_action(
            who=f"user:{input_data.user_id}",
            what=task.capability,
            where="core/orchestrator/operator_gate",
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
        return {
            "task_id": task.task_id,
            "capability": task.capability,
            "success": False,
            "error": error,
        }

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
        if current_mission and current_mission.status in {
            MissionStatus.WAITING_HUMAN, MissionStatus.WAITING_EXTERNAL_SERVICE,
        }:
            return current_mission.status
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
                "WAITING_APPROVAL": MissionStatus.WAITING_APPROVAL,
                "CANCELLED": MissionStatus.CANCELLED,
            }
            final = status_map.get(workflow_execution.status, MissionStatus.RUNNING)
            # A workflow engine status is not, by itself, proof that an
            # external action happened.  Keep the trust boundary here as a
            # second line of defence: a custom workflow/handler must not be
            # able to turn a simulated or explicitly unverified result into
            # a user-visible COMPLETED mission.
            if final == MissionStatus.COMPLETED and not self._workflow_completion_is_verified(
                workflow_execution
            ):
                logger.warning(
                    "Workflow %s reported COMPLETED without verified results; "
                    "downgrading mission %s to FAILED",
                    workflow_execution.workflow_id,
                    mission_id,
                )
                final = MissionStatus.FAILED
            await self.mission_system.update_status(
                mission_id,
                final,
                verified_completion=final == MissionStatus.COMPLETED,
            )
            return final

        graph = self.mission_system.get_task_graph(mission_id)
        if graph is None:
            await self.mission_system.update_status(mission_id, MissionStatus.FAILED)
            return MissionStatus.FAILED

        if graph.has_failures():
            await self.mission_system.update_status(mission_id, MissionStatus.FAILED)
            return MissionStatus.FAILED

        if graph.all_completed():
            mission = self.mission_system.get(mission_id)
            if mission is not None and self._mission_completion_is_verified(mission):
                await self.mission_system.update_status(
                    mission_id,
                    MissionStatus.COMPLETED,
                    verified_completion=True,
                )
                return MissionStatus.COMPLETED
            await self.mission_system.update_status(mission_id, MissionStatus.FAILED)
            return MissionStatus.FAILED

        return MissionStatus.RUNNING

    @staticmethod
    def _workflow_completion_is_verified(execution: WorkflowExecution) -> bool:
        """Return whether a COMPLETED workflow has trustworthy step outputs.

        ``WorkflowEngine`` already validates side-effect actions.  This
        boundary also protects callers that construct ``WorkflowExecution``
        themselves (custom workflows, tests, or future integrations).
        Missing metadata is tolerated for read-only results; explicit
        simulation/unavailability/unverified flags are never tolerated.
        """
        if execution.status != "COMPLETED" or not execution.step_results:
            return False

        forbidden_statuses = {"FAILED", "CANCELLED", "WAITING_APPROVAL", "UNAVAILABLE", "SIMULATED", "NOT_EXECUTED"}
        forbidden_modes = {"MOCK", "SIMULATED", "LOCAL_SIMULATION", "EMERGENCY_WORKFLOW"}
        for result in execution.step_results.values():
            if result.status.value != "SUCCESS":
                return False
            output = result.output if isinstance(result.output, dict) else {}
            if str(output.get("status", "")).upper() in forbidden_statuses:
                return False
            if output.get("executed") is False or output.get("verified") is False:
                return False
            if str(output.get("mode", "")).upper() in forbidden_modes:
                return False
            if output.get("stub") is True or output.get("mock") is True:
                return False
        return True

    @staticmethod
    def _mission_completion_is_verified(mission: Any) -> bool:
        """Check task evidence before allowing a mission completion event."""
        tasks = getattr(mission, "tasks", []) or []
        if not tasks:
            return False
        forbidden_statuses = {"FAILED", "CANCELLED", "WAITING_APPROVAL", "WAITING_EXTERNAL", "SKIPPED"}
        forbidden_modes = {"MOCK", "SIMULATED", "LOCAL_SIMULATION", "EMERGENCY_WORKFLOW"}
        for task in tasks:
            if getattr(task.status, "value", task.status) != "SUCCESS":
                return False
            result = task.result if isinstance(task.result, dict) else {}
            if not result:
                return False
            nested = result.get("sub_result", {})
            connector = nested.get("output", {}).get("result", {}) if isinstance(nested, dict) else {}
            for output in (result, connector):
                if not isinstance(output, dict):
                    continue
                if str(output.get("status", "")).upper() in forbidden_statuses:
                    return False
                if output.get("verified") is False or output.get("executed") is False:
                    return False
                if str(output.get("mode", "")).upper() in forbidden_modes:
                    return False
                if output.get("stub") is True or output.get("mock") is True:
                    return False
        return True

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
        existing = self.context_engine.get(session_id)
        if existing is not None and existing.user.user_id != input_data.user_id:
            raise ValueError("session_id déjà associé à un autre utilisateur")
        if existing is None:
            permissions = list(input_data.context.get("permissions", []))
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

    @staticmethod
    def _is_capability_question(text: str) -> bool:
        # Le classifieur reste l'unique définition de ce signal; l'orchestrateur
        # ne fait que l'utiliser pour choisir le contexte à charger.
        from core.intelligence.agents.intent_classifier import IntentClassifierLLM

        return IntentClassifierLLM._is_capability_question(text)

    @staticmethod
    def _is_neutral_wake_or_identity_message(text: str) -> bool:
        """Keep a wake word or identity question out of a pending safety case."""
        normalized = " ".join(text.casefold().split()).strip(" .,!?;:¿¡")
        return normalized in {
            "tess",
            "tess signifie quoi",
            "que signifie tess",
            "c'est quoi tess",
            "c’est quoi tess",
            "qui est tess",
        } or TessOrchestrator._is_hypothetical_safety_question(text)

    @staticmethod
    def _is_hypothetical_safety_question(text: str) -> bool:
        from core.intelligence.agents.intent_classifier import IntentClassifierLLM

        return IntentClassifierLLM._is_hypothetical_safety_question(text)

    async def _classify_intent(
        self,
        text: str,
        *,
        enriched_text: str,
        alert_mode: bool = False,
        user_id: str = "",
        pending_case: dict[str, Any] | None = None,
        force_model: bool = False,
    ) -> IntentResult:
        """Classe le nécessaire sans doubler le passage LLM conversationnel."""
        baseline = self.intent_engine.classify(text, resolved_text=enriched_text)
        # Un dossier de sécurité en cours est l'état conversationnel canonique.
        # Un suivi (« Kasika », « oui », « bonjour ») complète ce dossier ; il
        # ne doit jamais être reclassé comme une nouvelle intention ou un autre
        # domaine. Cette transition est déterministe et ne consomme aucun appel
        # LLM supplémentaire : le LLM reste responsable de la formulation.
        if (
            isinstance(pending_case, dict)
            and pending_case.get("domain") in {"safety", "emergency"}
            and pending_case.get("status") == "NEEDS_INFORMATION"
            and self._intent_classifier is None
            and not self._is_neutral_wake_or_identity_message(text)
        ):
            collected = pending_case.get("collected") or {}
            missing = list(
                collected.get("missing_information")
                or pending_case.get("missing_information")
                or []
            )
            existing_risk = baseline.risk_level
            if pending_case.get("danger_immediate") is True:
                existing_risk = RiskLevel.CRITICAL
            elif existing_risk not in {RiskLevel.HIGH, RiskLevel.CRITICAL}:
                existing_risk = RiskLevel.HIGH
            return baseline.model_copy(update={
                "intent_type": "clarification_required",
                "classified_domain": "safety",
                "confidence": max(baseline.confidence, 0.99),
                "risk_level": existing_risk,
                "severity": IntentSeverity.EMERGENCY if existing_risk == RiskLevel.CRITICAL else IntentSeverity.ELEVATED,
                "requires_confirmation": False,
                "action_requested": False,
                "requested_action": pending_case.get("requested_action") or "collect_safety_report",
                "missing_information": missing,
                "location_required": "location" in missing,
                "required_agents": [],
                "suggested_workflow": None,
                "metadata": {
                    **baseline.metadata,
                    "dialogue_state": "safety_intake",
                    "case_domain": "safety",
                    "document_type": pending_case.get("document_type") or "incident_report",
                    "requested_action": pending_case.get("requested_action") or "collect_safety_report",
                    "pending_case_follow_up": True,
                    "case_id": pending_case.get("case_id"),
                },
            })
        # Une conversation générale est déjà suffisamment déterminée pour
        # laisser le DialogueLLMAgent comprendre et répondre en un seul appel.
        # Les demandes opérationnelles, sensibles ou dépendantes d'une
        # mémoire restent dans le classifieur contrôlé.
        dialogue_only = (
            # Dès qu'une façade de classification est branchée, le baseline
            # heuristique ne peut pas décider qu'une formulation nouvelle est
            # purement conversationnelle. Le LLM doit d'abord l'interpréter;
            # ce raccourci reste réservé au mode legacy sans cerveau connecté.
            self._intent_classifier is None
            and not force_model
            and not alert_mode
            and baseline.intent_type == "general_query"
            and not baseline.action_requested
            # Une question sur l'identité ou les capacités doit passer par la
            # façade cognitive afin que l'orchestrateur fournisse l'état
            # runtime compact; elle ne doit pas être aplatie en conversation
            # légère avant d'atteindre le cerveau.
            and not self._is_capability_question(text)
            and not self._should_retrieve_memory(text)
        )
        if dialogue_only:
            return baseline.model_copy(update={
                "metadata": {
                    **baseline.metadata,
                    "dialogue_only": True,
                    "action_not_requested": True,
                },
            })
        if self._intent_classifier is not None:
            catalog = build_capability_catalog(
                agent_registry=self.agent_registry,
                tool_registry=self.tool_registry,
                connect_service=get_connect_service(),
                user_id=user_id,
            )
            catalog["request_context"] = {
                "location_hint": enriched_text if "location" in enriched_text.lower() else None,
                "country": None,
            }
            catalog["workflows"] = self.workflow_engine.list_workflows()
            classified = await self._intent_classifier.classify(
                text,
                resolved_text=enriched_text,
                capability_catalog=catalog,
                alert_mode=alert_mode,
            )
            if classified.metadata.get("case_lookup"):
                # A lookup is read-only: it may inspect the already-owned case
                # but must not be forced back through safety intake or treated
                # as a new operational request.
                return classified.model_copy(update={
                    "intent_type": "general_query",
                    "action_requested": False,
                    "requested_action": None,
                    "missing_information": [],
                    "metadata": {
                        **classified.metadata,
                        "case_lookup": True,
                        "action_not_requested": True,
                    },
                })
            # A pending safety case must not swallow a new request from a
            # different operational domain.  The baseline classifier is the
            # already-validated lightweight signal for this boundary; keep
            # genuine safety follow-ups attached to the case, but let a
            # banking/commerce/city request take its own route.
            if (
                isinstance(pending_case, dict)
                and pending_case.get("domain") in {"safety", "emergency"}
                and pending_case.get("status") == "NEEDS_INFORMATION"
                and baseline.classified_domain not in {"general", "safety", "emergency"}
            ):
                return classified
            if (
                isinstance(pending_case, dict)
                and pending_case.get("domain") in {"safety", "emergency"}
                and pending_case.get("status") == "NEEDS_INFORMATION"
                and not self._is_neutral_wake_or_identity_message(text)
            ):
                collected = pending_case.get("collected") or {}
                missing = list(
                    collected.get("missing_information")
                    or pending_case.get("missing_information")
                    or []
                )
                if classified.action_requested:
                    # Le LLM peut transformer un suivi en demande de capacité;
                    # le dossier garde son domaine et son niveau de risque,
                    # mais aucune exécution n'est autorisée ici.
                    return classified.model_copy(update={
                        "classified_domain": "safety",
                        "risk_level": max(
                            classified.risk_level,
                            RiskLevel.HIGH,
                            key=lambda item: {
                                RiskLevel.LOW: 0,
                                RiskLevel.MEDIUM: 1,
                                RiskLevel.HIGH: 2,
                                RiskLevel.CRITICAL: 3,
                            }[item],
                        ),
                        "metadata": {
                            **classified.metadata,
                            "dialogue_state": "safety_intake",
                            "pending_case_follow_up": True,
                            "case_id": pending_case.get("case_id"),
                        },
                    })
                # Une relance ordinaire reste attachée au dossier sans
                # fabriquer une nouvelle mission ni une nouvelle capacité.
                return baseline.model_copy(update={
                    "intent_type": "clarification_required",
                    "classified_domain": "safety",
                    "confidence": max(baseline.confidence, 0.99),
                    "risk_level": RiskLevel.HIGH,
                    "severity": IntentSeverity.ELEVATED,
                    "requires_confirmation": False,
                    "action_requested": False,
                    "requested_action": pending_case.get("requested_action") or "collect_safety_report",
                    "missing_information": missing,
                    "location_required": "location" in missing,
                    "required_agents": [],
                    "suggested_workflow": None,
                    "metadata": {
                        **baseline.metadata,
                        "dialogue_state": "safety_intake",
                        "case_domain": "safety",
                        "document_type": pending_case.get("document_type") or "incident_report",
                        "requested_action": pending_case.get("requested_action") or "collect_safety_report",
                        "pending_case_follow_up": True,
                        "case_id": pending_case.get("case_id"),
                    },
                })
            return classified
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
                "conversation_answer": intent_result.metadata.get("conversation_answer"),
                "clarification_answer": intent_result.metadata.get("clarification_answer"),
                "llm_enriched": intent_result.metadata.get("llm_enriched") is True,
                "llm_fallback": intent_result.metadata.get("llm_fallback") is True,
                "case_lookup": bool(intent_result.metadata.get("case_lookup")),
                "semantic_safety_risk": bool(intent_result.metadata.get("semantic_safety_risk")),
                "post_incident_report": bool(intent_result.metadata.get("post_incident_report")),
                "information_need": intent_result.metadata.get("information_need", "none"),
                "information_query": intent_result.metadata.get("information_query"),
                "information_scope": intent_result.metadata.get("information_scope", "none"),
                "target_data_scope": intent_result.metadata.get("target_data_scope", "none"),
                "routing_candidate_agent_ids": intent_result.metadata.get(
                    "routing_candidate_agent_ids", []
                ),
                "action_requested": intent_result.action_requested,
                "requested_action": intent_result.requested_action,
            },
        )

    def _build_merged_context(
        self,
        input_data: ProcessMessageInput,
        intent_result: IntentResult,
        tess_ctx: Any,
        enriched_text: str,
        resolved_refs: list,
        relevant_memory: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        permissions = (
            list(tess_ctx.permissions)
            if tess_ctx is not None
            else list(input_data.context.get("permissions", ["location:read"]))
        )
        safe_input_context = {
            key: value
            for key, value in input_data.context.items()
        }
        safe_request_context = safe_input_context.get("request_context")
        if isinstance(safe_request_context, dict) and "progress_callback" in safe_request_context:
            safe_input_context["request_context"] = {
                key: value
                for key, value in safe_request_context.items()
                if key != "progress_callback"
            }
        merged: dict[str, Any] = {
            **safe_input_context,
            "session_id": input_data.session_id,
            "user_id": input_data.user_id,
            "domain": intent_result.classified_domain,
            "permissions": permissions,
            "intent": intent_result.model_dump(),
            "text": input_data.text,
            "enriched_text": enriched_text,
            "resolved_references": [r.model_dump() for r in resolved_refs],
            "relevant_memory": list(relevant_memory or []),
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

    async def _retrieve_relevant_memory(
        self,
        *,
        user_id: str,
        query: str,
        top_k: int = 5,
        force_runtime_knowledge: bool = False,
        knowledge_scope: str = "none",
    ) -> list[dict[str, Any]]:
        """Retrieve scoped semantic memory for the LLM context envelope.

        Memory retrieval is advisory: a database/vector outage must be visible
        in logs but must not turn an otherwise valid chat request into a fake
        success or an unrelated mission.  The vector store itself remains the
        configured pgvector store in production; tests may inject an in-memory
        implementation.
        """
        if not query.strip() or not user_id:
            return []
        # Safety intake is already carried by the durable case and the bounded
        # conversation context. Semantic memory is neither authoritative nor
        # useful for a live incident, and its embedding call can fail or add
        # latency before the dialogue model answers.
        # A real safety disclosure must stay out of semantic memory: its
        # durable case and bounded conversation context are authoritative.
        # A hypothetical capability question can contain the same safety
        # vocabulary, however, and an explicit runtime-knowledge request must
        # still retrieve the verified capability facts needed to answer it.
        if (
            self._is_safety_intake_text(query)
            and not force_runtime_knowledge
            and not self._is_hypothetical_safety_question(query)
        ):
            return []
        from core.knowledge.runtime import build_runtime_knowledge

        canonical_memory: list[dict[str, Any]] = []
        if knowledge_scope in {"identity", "mission", "architecture", "governance", "none"}:
            try:
                from core.knowledge.canonical import CanonicalKnowledgeStore

                canonical_categories = (
                    {"identity", "mission"}
                    if knowledge_scope == "identity"
                    else {"mission"}
                    if knowledge_scope == "mission"
                    else {knowledge_scope}
                )
                records = (
                    await CanonicalKnowledgeStore().list_current_by_categories(
                        canonical_categories, limit=top_k
                    )
                    if knowledge_scope != "none"
                    else await CanonicalKnowledgeStore().search_current(query, limit=top_k)
                )
                canonical_memory = [
                    {
                        "id": f"knowledge:{record.knowledge_id}:v{record.version}",
                        "content": record.content or str(record.value),
                        "score": 1.0,
                        "metadata": {
                            "knowledge_id": record.knowledge_id,
                            "knowledge_version": record.version,
                            "knowledge_status": record.status.value,
                            "source_id": record.knowledge_id,
                            "source_type": record.source_type,
                            "source": record.source,
                            "category": record.category,
                            "verification_status": record.verification_status.value,
                            "confidence": record.confidence,
                            "citation": record.source,
                        },
                    }
                    for record in records
                ]
            except Exception as exc:
                logger.warning("Connaissance canonique indisponible: %s", exc)

        runtime_memory = (
            build_runtime_knowledge(
                agent_registry=self.agent_registry,
                tool_registry=self.tool_registry,
                workflow_engine=self.workflow_engine,
            )
            if force_runtime_knowledge or self._should_include_runtime_knowledge(query)
            else []
        )
        try:
            scoped_results = await self.memory.vector.search(
                query,
                namespace=f"tenant:{user_id}",
                top_k=top_k,
                min_score=0.35,
            )
            public_results = await self.memory.vector.search(
                query,
                namespace="knowledge:public",
                top_k=top_k,
                min_score=0.35,
            )
            results = sorted(
                [*scoped_results, *public_results],
                key=lambda result: result.score,
                reverse=True,
            )[:top_k]
        except Exception as exc:
            logger.warning("RAG mémoire indisponible pour la session: %s", exc)
            return [*canonical_memory, *runtime_memory]
        semantic_memory = [
            {
                "id": result.document.id,
                "content": result.document.content[:2000],
                "score": round(result.score, 4),
                "metadata": {
                    key: value
                    for key, value in result.document.metadata.items()
                    if key not in {"content", "embedding"}
                },
            }
            for result in results
        ]
        return [*canonical_memory, *runtime_memory, *semantic_memory]

    @staticmethod
    def _should_include_runtime_knowledge(query: str) -> bool:
        """Expose runtime catalogs only for explicit system-capability questions.

        A safety disclosure, a follow-up, or a long conversation may require
        context, but it must not receive the complete agent/tool registry.
        The registry is supplied progressively when the cognitive path asks
        about actual capabilities or runtime state.
        """
        normalized = " ".join(query.casefold().split())
        return any(
            marker in normalized
            for marker in (
                "qui es-tu", "qui es tu", "ton identité", "ton identite",
                "qui t'a créé", "qui t'a cree", "qui t’as créé", "qui t’as cree",
                "quels agents", "quelles capacités", "quelles capacites",
                "quels outils", "outils disponibles", "agents disponibles",
                "capacités disponibles", "capacites disponibles",
                "état du système", "etat du systeme", "état technique",
                "etat technique", "provider", "fournisseur llm", "modèle utilisé",
                "modèle utilises", "modele utilise", "modele utilises",
                "outils sont disponibles", "runtime",
            )
        )

    @staticmethod
    def _should_retrieve_memory(query: str) -> bool:
        """Évite un appel embeddings pour une conversation sans contexte utile."""
        normalized = " ".join(query.lower().split())
        if not normalized:
            return False
        if len(normalized) >= 80:
            return True
        return any(
            marker in normalized
            for marker in (
                "qui es-tu", "qui es tu", "ton identité", "ton identite",
                "qui t'a créé", "qui t'a cree", "qui t’as créé", "qui t’as cree",
                "modèle utilise", "modele utilise", "modèle utilises", "modele utilises",
                "outils sont disponibles",
                "explique en détail", "explique en detail", "explique-moi",
                "explique moi", "détaille", "detaille", "documentation",
                "sur toi", "sur t.e.s.s.", "à propos de toi", "a propos de toi",
                "plus de détails", "plus de details", "en détail", "en detail",
                "qu'est-ce que tess", "qu est ce que tess",
                "base de connaissances", "informations vérifiées",
                "informations verifiees",
                "souviens",
                "rappelle",
                "historique",
                "notre conversation",
                "important",
                "dossier",
                "situation",
                "préférence",
                "preference",
                "danger",
                "couteau",
                "menace",
                "urgence",
                "frappe",
                "peur",
                "sous le lit",
                "personne chez",
            )
        )

    @staticmethod
    def _is_safety_intake_text(query: str) -> bool:
        normalized = " ".join(query.casefold().split())
        return any(
            marker in normalized
            for marker in (
                "feu", "brûle", "brule", "incendie", "danger", "urgence",
                "couteau", "arme", "menace", "sous le lit", "en danger",
                "maison est en train de brûler", "maison est en train de bruler",
            )
        )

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
        secured_handler = self._wrap_workflow_handler(
            self.workflow_engine._agent_handler,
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
            "auto_confirm": bool(
                input_data.context.get("auto_confirm", False)
                or input_data.context.get("confirmation_present", False)
            ),
        }
        auto_confirm = bool(
            input_data.context.get("auto_confirm")
            or input_data.context.get("confirmation_present")
            or not intent_result.requires_confirmation
        )

        execution = await self.workflow_engine.execute(
            workflow_id,
            wf_ctx,
            auto_confirm=auto_confirm,
            agent_handler=secured_handler,
        )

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
        intent_type = str(intent.entities.get("intent_type", ""))
        # Une session invitée peut converser sans compte. Cela ne lui donne
        # aucun droit d'exécution : les intents opérationnels continuent de
        # passer par le PolicyEngine et restent protégés par l'authentification.
        # Ce cas explicite évite que le rôle technique ``guest`` soit traité
        # comme une tentative d'accès à un agent pour un simple dialogue.
        if (
            input_data.context.get("request_context", {}).get("guest_mode") is True
            and intent_type == "general_query"
            and intent.risk_level == RiskLevel.LOW
        ):
            return PolicyDecision(
                allowed=True,
                requires_confirmation=False,
                requires_authentication=False,
                requires_human_escalation=False,
                reason="Conversation publique à faible risque — aucune authentification requise",
                applied_policies=["guest-conversation-low-risk"],
            )
        return evaluate_intent_policy(
            self.policy_engine,
            raw_text=intent.raw_text,
            domain=intent.classified_domain,
            agent_ids=agent_ids,
            user_id=input_data.user_id,
            user_roles=user_roles,
            risk_level=intent.risk_level,
            metadata=intent.entities,
        )

    async def _emit_phase(
        self,
        phase: OrchestratorPhase,
        correlation_id: str,
        events_emitted: list[str],
        progress_callback: Any | None = None,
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
        if progress_callback is not None:
            update = progress_callback(phase.value)
            if inspect.isawaitable(update):
                await update


def create_tess_core(
    agent_registry: AgentRegistry | None = None,
    *,
    bootstrap_integrations: bool = True,
    tool_registry: InMemoryToolRegistry | None = None,
    workflow_agent_registry: InMemoryAgentRegistry | None = None,
    event_bus: AsyncEventBus | None = None,
    llm_provider: LLMProvider | None = None,
    gatekeeper: AutonomyGatekeeper | None = None,
    autonomy_budget: AutonomyBudget | None = None,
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

    # One configured provider instance is shared by classification and
    # planning. The API facade receives the same instance from the platform
    # bootstrap for dialogue generation and usage accounting.
    if llm_provider is None:
        from core.intelligence.factory import create_llm_provider

        llm_provider = create_llm_provider()
    intent_engine = IntentEngine(agent_registry=registry)
    intent_classifier = _create_intent_classifier(
        intent_engine, registry, tools, llm=llm_provider
    )
    llm_planner = _create_llm_planner(llm=llm_provider)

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
        gatekeeper=gatekeeper,
        autonomy_budget=autonomy_budget,
        memory=memory,
        context_engine=ContextEngine(memory),
        intent_engine=intent_engine,
        intent_classifier=intent_classifier,
        workflow_engine=workflow_engine,
        tool_registry=tools,
        llm_planner=llm_planner,
    )


def _create_intent_classifier(
    intent_engine: IntentEngine,
    agent_registry: AgentRegistry | None = None,
    tool_registry: InMemoryToolRegistry | None = None,
    *,
    llm: LLMProvider | None = None,
) -> Any | None:
    """Branche toujours la façade AI Gateway.

    Avec des credentials, le provider configuré est utilisé. Sans credentials,
    le provider heuristique reste explicitement signalé comme fallback dans les
    métadonnées du résultat, au lieu de désactiver silencieusement la façade.
    """
    from core.intelligence.config import get_ai_settings
    settings = get_ai_settings()
    from core.intelligence.agents.intent_classifier import IntentClassifierLLM
    if llm is None:
        from core.intelligence.factory import create_llm_provider

        llm = create_llm_provider(settings)

    return IntentClassifierLLM(
        intent_engine=intent_engine,
        llm=llm,
        capability_provider=(
            lambda: build_capability_catalog(
                agent_registry=agent_registry,
                tool_registry=tool_registry,
            )
        ),
    )


def _create_llm_planner(*, llm: LLMProvider | None = None) -> PlanningLLMAgent | None:
    """Enable LLM planning only when explicitly configured."""
    from core.intelligence.config import get_ai_settings
    settings = get_ai_settings()
    if not settings.ai_enrich_plan or not settings.has_llm_credentials():
        return None
    if llm is None:
        from core.intelligence.factory import create_llm_provider

        llm = create_llm_provider(settings)
    return PlanningLLMAgent(llm=llm)
