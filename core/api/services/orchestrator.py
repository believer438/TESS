"""Adaptateur Orchestrator — TessOrchestrator + Context/Intent engines."""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import UTC, datetime
import logging
import re
from typing import TYPE_CHECKING
from uuid import uuid4

from core.api.schemas import (
    ChatMessageResponse,
    MissionPriority as ApiMissionPriority,
    MissionSchema,
    MissionStatus as ApiMissionStatus,
    TraceContext,
    UserContext,
)
from core.api.services.mappers import (
    api_priority_to_core,
    api_status_to_core,
    core_status_to_api,
    mission_to_schema,
)
from core.api.services.response_composer import (
    LLM_UNAVAILABLE_MESSAGE,
    compact_user_reply,
    compose_offline_conversation_reply,
    compose_reply,
)
from core.cases import CaseRecord, CaseService, CaseStatus, render_case_document
from core.context.engine import ContextEngine
from core.intelligence.agents.dialogue import DialogueLLMAgent
from core.intelligence.base import LLMProvider
from core.intelligence.conversation_modes import conversation_profile
from core.intelligence.capabilities import build_capability_catalog
from core.intelligence.capabilities import compact_capability_catalog
from core.intelligence.capabilities import resolve_capability_request
from core.intelligence.internal_requests import resolve_internal_requests
from core.intelligence.self_knowledge import build_execution_state, build_self_knowledge
from core.intent.engine import IntentEngine
from core.mission.models import CreateMissionInput, MissionType
from core.memory.vector_store import VectorDocument
from core.knowledge.gate import (
    assess_grounding,
    assess_research_grounding,
    research_sources,
    requires_grounding,
    safe_unknown_answer,
)
from core.orchestrator.orchestrator import ProcessMessageInput, TessOrchestrator
from core.types.common import TraceContext as CoreTraceContext
from core.ecosystem.service import EcosystemRegistry
from core.tasks.followups import FollowUp

if TYPE_CHECKING:
    from core.knowledge.rag import RAGService
    from core.coordination.service import CoordinationRequest, CoordinationResponse, CoordinationService

logger = logging.getLogger(__name__)


class OrchestratorService:
    """Façade API — pipeline Context/Intent/Workflow via TessOrchestrator."""

    @staticmethod
    def _case_summary_view(case: object) -> dict[str, object] | None:
        """Build an explicitly requestable, bounded view of a user's case."""
        if not isinstance(case, dict):
            return None
        summary = case.get("description") or case.get("draft_text")
        if not isinstance(summary, str) or not summary.strip():
            return None
        return {
            "summary": summary.strip()[:1200],
            "status": str(case.get("status") or ""),
            "domain": str(case.get("domain") or ""),
        }

    def __init__(
        self,
        orchestrator: TessOrchestrator,
        context_engine: ContextEngine | None = None,
        intent_engine: IntentEngine | None = None,
        llm_provider: LLMProvider | None = None,
        case_service: CaseService | None = None,
        ecosystem: EcosystemRegistry | None = None,
    ) -> None:
        self._orchestrator = orchestrator
        self._context_engine = context_engine or ContextEngine()
        # Keep the API facade on the same registry-backed cognitive contract
        # as the Core. A standalone service must not silently restore the
        # legacy keyword router before the model gets the request.
        self._intent_engine = intent_engine or IntentEngine(
            agent_registry=orchestrator.agent_registry
        )
        self._llm_provider = llm_provider
        self._dialogue_llm = DialogueLLMAgent(llm_provider) if llm_provider is not None else None
        self._connect_service = None
        self._session_contexts: dict[str, dict] = {}
        # L'historique conversationnel invité reste limité à la session. En
        # revanche, un dossier de sécurité est persisté par CaseService afin
        # de survivre à un redémarrage et d'être réclamable après connexion.
        # Le cache mémoire ne sert que de filet de secours si le stockage est
        # momentanément indisponible.
        self._guest_cases: dict[tuple[str, str], CaseRecord] = {}
        self._guest_histories: dict[tuple[str, str], list[dict[str, str]]] = {}
        self._case_service = case_service or CaseService()
        self._memory_tasks: set[asyncio.Task[None]] = set()
        self._ecosystem = ecosystem
        self._coordination: CoordinationService | None = None
        self._rag: RAGService | None = None

    @staticmethod
    def _reusable_classifier_answer(
        intent_entities: dict[str, Any],
        *,
        profile: str,
        dialogue_state: str | None,
        history: list[dict[str, Any]],
        history_summary: str | None,
        outcome: dict[str, Any],
    ) -> str | None:
        """Reuse only a real model answer from a context-free chat turn.

        Operational, factual, history-dependent and safety conversations go
        through the dialogue pass with their verified runtime context.
        """
        answer = intent_entities.get("conversation_answer")
        if not isinstance(answer, str) or not answer.strip() or len(answer) > 1000:
            return None
        if (
            intent_entities.get("llm_enriched") is not True
            or intent_entities.get("llm_fallback") is True
            or intent_entities.get("intent_type") != "general_query"
            or intent_entities.get("action_requested") is not False
            or intent_entities.get("requested_action")
            or intent_entities.get("information_need", "none") != "none"
            or intent_entities.get("case_lookup") is True
        ):
            return None
        if (
            profile != "normal"
            or dialogue_state is not None
            or history
            or not isinstance(history_summary, str)
            or history_summary.strip()
            or outcome.get("status") != "CONVERSATIONAL"
            or outcome.get("case") is not None
            or outcome.get("waiting_for_user")
            or outcome.get("missing_information")
            or outcome.get("informational_question")
            or outcome.get("informational_request")
            or outcome.get("capability_question")
            or outcome.get("information_need", "none") != "none"
            or outcome.get("history_dependent")
            or outcome.get("tasks_executed", 0)
            or outcome.get("errors")
            or outcome.get("external_action_executed")
            or outcome.get("requires_confirmation")
            or outcome.get("relevant_memory")
            or outcome.get("authoritative_runtime")
            or outcome.get("situation_state")
            or outcome.get("coordination_response")
            or outcome.get("capability_resolution")
        ):
            return None
        knowledge_gate = outcome.get("knowledge_gate")
        if isinstance(knowledge_gate, dict) and knowledge_gate.get("must_admit_unknown"):
            return None
        execution_state = outcome.get("execution_state")
        if isinstance(execution_state, dict) and execution_state.get("requested"):
            return None
        ecosystem = outcome.get("ecosystem_registry")
        if isinstance(ecosystem, dict) and ecosystem.get("registry_available"):
            return None
        verified_results = outcome.get("verified_results", {})
        if not isinstance(verified_results, dict) or any(verified_results.values()):
            return None
        return answer.strip()

    @property
    def core(self) -> TessOrchestrator:
        return self._orchestrator

    @property
    def case_service(self) -> CaseService:
        return self._case_service

    def bind_connect_service(self, connect_service: object) -> None:
        """Expose l'état des connecteurs au catalogue LLM, sans donner d'accès d'exécution."""
        self._connect_service = connect_service

    def bind_rag(self, rag: RAGService) -> None:
        self._rag = rag

    def bind_ecosystem(self, registry: EcosystemRegistry) -> None:
        """Expose le contexte vérifié du registre sans exposer son exécution."""
        self._ecosystem = registry

    def bind_coordination(self, service: CoordinationService) -> None:
        """Bind the durable planner without giving the LLM execution rights."""
        self._coordination = service

    async def handle_follow_up_due(self, follow_up: FollowUp) -> None:
        """Réveille le Core; le watcher ne contient aucune décision métier."""
        session_id = follow_up.session_id
        if not session_id and follow_up.case_id:
            case = await self._case_service.get(follow_up.case_id, follow_up.user_id)
            session_id = case.session_id if case is not None else None
        session_id = session_id or f"followup_{follow_up.follow_up_id}"
        user = UserContext(
            user_id=follow_up.user_id,
            session_id=session_id,
            roles=["user"],
            permissions=[],
        )
        trace = TraceContext(
            request_id=f"req_{uuid4().hex[:12]}",
            correlation_id=f"corr_{uuid4().hex[:12]}",
        )
        await self.process_message(
            "Réévalue le dossier suivi à l'échéance et détermine la prochaine étape autorisée.",
            user,
            trace,
            request_context={
                "mode": "operational",
                "follow_up_due": follow_up.model_dump(mode="json"),
                "analysis_mode": True,
            },
        )

    async def handle_coordination_response(
        self,
        request: CoordinationRequest,
        response: CoordinationResponse,
    ) -> None:
        """Re-evaluate a CASE after a verified response from a participant."""
        session_id = f"coordination_{request.request_id}"
        if request.case_id:
            case = await self._case_service.get(request.case_id, request.user_id)
            if case is not None:
                session_id = case.session_id
        user = UserContext(
            user_id=request.user_id,
            session_id=session_id,
            roles=["user"],
            permissions=[],
        )
        trace = TraceContext(
            request_id=f"req_{uuid4().hex[:12]}",
            correlation_id=f"corr_{uuid4().hex[:12]}",
        )
        await self.process_message(
            "Réévalue le dossier après la réponse reçue et détermine la prochaine étape autorisée.",
            user,
            trace,
            request_context={
                "mode": "operational",
                "analysis_mode": True,
                "coordination_response": {
                    "request": request.model_dump(mode="json"),
                    "response": response.model_dump(mode="json"),
                },
            },
        )

    async def process_message(
        self,
        text: str,
        user: UserContext,
        trace: TraceContext,
        authorization: str | None = None,
        request_context: dict | None = None,
    ) -> ChatMessageResponse:
        existing_context = self._context_engine.get(user.session_id)
        if existing_context is not None and existing_context.user.user_id != user.user_id:
            raise ValueError("session_id déjà associé à un autre utilisateur")
        if existing_context is None:
            self._context_engine.create_default(
                session_id=user.session_id,
                user_id=user.user_id,
                permissions=user.permissions,
            )

        guest_mode = bool((request_context or {}).get("guest_mode", False)) or (
            "guest" in user.roles
            or user.user_id.startswith("guest_")
        )
        guest_case_key = (user.user_id, user.session_id)
        supplied_history = [
            item for item in (request_context or {}).get("conversation_history", [])
            if isinstance(item, dict)
            and item.get("role") in {"user", "assistant"}
            and isinstance(item.get("content"), str)
        ]
        conversation_summary = str((request_context or {}).get("conversation_summary") or "")[:2400]
        # The durable ConversationService is authoritative. The in-memory
        # history is only used by direct callers that do not pass the API
        # history; otherwise combining both would duplicate every turn.
        guest_history = (
            self._guest_histories.get(guest_case_key, [])
            if guest_mode and not supplied_history
            else []
        )
        conversation_history, conversation_summary = self._select_conversation_context(
            (guest_history + supplied_history)[-8:],
            conversation_summary,
            text,
        )
        history_dependent = bool(conversation_history or conversation_summary)
        pending_case = (
            self._guest_cases.get(guest_case_key)
            if guest_mode
            else await self._case_service.get_pending(user.user_id, user.session_id)
        )
        if guest_mode and pending_case is None:
            try:
                pending_case = await self._case_service.get_pending(
                    user.user_id,
                    user.session_id,
                )
            except Exception:
                logger.exception("Lecture du dossier invité persisté indisponible")
        # Une question conditionnelle sur les capacités ne constitue pas un
        # suivi de l'incident. Si une ancienne version a ouvert un dossier par
        # erreur sur ce type de phrase, clôturons uniquement ce brouillon afin
        # qu'il ne force plus tous les tours suivants en mode alerte.
        if pending_case is not None and self._is_hypothetical_safety_question(text):
            try:
                pending_case = await self._case_service.create_or_update(
                    user_id=user.user_id,
                    session_id=user.session_id,
                    values={
                        "status": CaseStatus.CANCELLED,
                        "next_question": None,
                        "submission_status": "NOT_SENT",
                    },
                    existing=pending_case,
                    event={
                        "type": "HYPOTHETICAL_SAFETY_QUESTION",
                        "case_closed_without_external_action": True,
                    },
                )
                if guest_mode:
                    self._guest_cases[guest_case_key] = pending_case
                pending_case = None
            except Exception:
                logger.exception("Impossible de clôturer le dossier de sécurité hypothétique")
        # A pending operational case is authoritative state, not conversation
        # history. Keep old turns out of the cognitive input while preserving
        # the case itself for genuine follow-ups and explicit references.
        if pending_case is not None:
            conversation_history = []
            conversation_summary = ""
            history_dependent = False
        # Un dossier préparé en mode invité peut être réclamé après connexion
        # si le frontend conserve son session_id. Le transfert est strictement
        # borné à cette session, change le propriétaire avant toute reprise et
        # ne déclenche aucune action externe.
        if not guest_mode and pending_case is None and user.session_id.startswith("guest_"):
            guest_entry = next(
                (
                    (key, value)
                    for key, value in self._guest_cases.items()
                    if key[1] == user.session_id
                ),
                None,
            )
            if guest_entry is None:
                try:
                    persisted_guest_case = await self._case_service.get_pending(
                        f"guest_{user.session_id}",
                        user.session_id,
                    )
                    if persisted_guest_case is not None:
                        guest_entry = ((f"guest_{user.session_id}", user.session_id), persisted_guest_case)
                except Exception:
                    logger.exception("Lecture du dossier invité à réclamer indisponible")
            if guest_entry is not None:
                guest_key, guest_case = guest_entry
                pending_case = guest_case.model_copy(
                    update={
                        "user_id": user.user_id,
                        "session_id": user.session_id,
                    }
                )
                await self._case_service.create_or_update(
                    user_id=user.user_id,
                    session_id=user.session_id,
                    values=pending_case.model_dump(mode="python"),
                    existing=guest_case,
                    event={"type": "GUEST_CASE_CLAIMED", "guest_session_id": user.session_id},
                )
                self._guest_cases.pop(guest_key, None)
        situation_service = getattr(self._case_service, "situation_service", None)
        situation_state = None
        if pending_case is not None and situation_service is not None and not guest_mode:
            situation_state = await situation_service.get_for_case(
                pending_case.case_id,
                user.user_id,
            )
        effective_text = text

        safety_follow_up = bool(
            pending_case is not None
            and getattr(pending_case, "domain", "") in {"safety", "emergency"}
        )
        # Le premier passage reste léger pour tout message initial : aucune
        # liste de mots ne décide si le texte « ressemble » à une opération.
        # DialogueLLMAgent peut demander ensuite mémoire, connaissance ou
        # capacité par les requêtes internes bornées.
        lightweight_dialogue = (
            (pending_case is None or safety_follow_up)
            and not bool((request_context or {}).get("alert_mode", False))
            and not bool((request_context or {}).get("analysis_mode", False))
            and not bool((request_context or {}).get("long_thinking", False))
        )

        resolved_text, references = self._context_engine.resolve_references(
            user.session_id, effective_text, user.user_id
        )
        tess_ctx = self._context_engine.assemble(user.session_id, user.user_id)
        retrieve_memory = getattr(self._orchestrator, "_retrieve_relevant_memory", None)
        # Un message court peut tout de même demander explicitement la base
        # documentaire interne. Dans ce cas, le mode « léger » ne doit pas
        # court-circuiter la recherche PgVector/Supabase.
        profile = conversation_profile(request_context)
        grounding_requested = requires_grounding(text)
        should_retrieve = getattr(self._orchestrator, "_should_retrieve_memory", None)
        retrieval_requested = grounding_requested or (
            bool(should_retrieve(text)) if callable(should_retrieve) else False
        )
        if profile == "search" or (
            (lightweight_dialogue or safety_follow_up) and not retrieval_requested
        ):
            # La recherche explicite est effectuée une seule fois par le Core.
            relevant_memory = []
            ecosystem_context = {"registry_available": False, "deferred": True}
        else:
            relevant_memory = (
                await retrieve_memory(user_id=user.user_id, query=text)
                if callable(retrieve_memory)
                else []
            )
            ecosystem_context = (
                await self._ecosystem.snapshot(user.user_id)
                if self._ecosystem is not None
                else {"registry_available": False}
            )
        # A social turn must never inherit a technical knowledge record just
        # because the vector store found a semantically similar document.
        # Grounding is reserved for an explicit technical/runtime question.
        knowledge_gate = (
            assess_research_grounding(relevant_memory)
            if profile == "search" else assess_grounding(text, relevant_memory)
        )
        merged_context = {
            **(tess_ctx.model_dump(mode="json") if tess_ctx else {}),
            "roles": user.roles,
            "permissions": user.permissions,
            "resolved_references": [r.model_dump(mode="json") for r in references],
            "request_context": {
                "mode": str((request_context or {}).get("mode", "assistant"))[:32],
                "analysis_mode": bool((request_context or {}).get("analysis_mode", False)),
                "long_thinking": bool((request_context or {}).get("long_thinking", False)),
                "confirmed": bool((request_context or {}).get("confirmed", False)),
                "alert_mode": bool((request_context or {}).get("alert_mode", False)),
                "guest_mode": guest_mode,
                "coordination_response": (request_context or {}).get("coordination_response"),
                "pending_case": (
                    pending_case.model_dump(mode="json") if pending_case is not None else None
                ),
                "progress_callback": (request_context or {}).get("progress_callback"),
                "conversation_history": [
                    {"role": item["role"], "content": item["content"][:1200]}
                    for item in conversation_history
                ],
                "conversation_summary": conversation_summary,
                "history_dependent": history_dependent,
            },
            "confirmation_present": bool((request_context or {}).get("confirmed", False)),
            "relevant_memory": relevant_memory,
            "knowledge_gate": knowledge_gate.as_context(),
            "authoritative_runtime": [
                item for item in relevant_memory
                if item.get("metadata", {}).get("source_type") == "runtime_authoritative"
            ],
            "ecosystem_registry": ecosystem_context,
            "situation_state": (
                situation_state.model_dump(mode="json")
                if situation_state is not None else None
            ),
        }
        self._context_engine.record_turn(user.session_id, "user", text)

        core_trace = CoreTraceContext(
            request_id=trace.request_id,
            correlation_id=trace.correlation_id,
            mission_id=trace.mission_id,
            task_id=trace.task_id,
        )

        result = await self._orchestrator.process_message(
            ProcessMessageInput(
                # Le message courant reste l'entrée cognitive. Le dossier
                # déjà ouvert est transmis séparément dans request_context :
                # concaténer tout le brouillon au texte poussait le
                # classifieur à reclasser chaque suivi comme une nouvelle
                # déclaration d'urgence.
                text=text,
                session_id=user.session_id,
                user_id=user.user_id,
                trace=core_trace,
                context=merged_context,
                authorization=authorization,
            )
        )
        case_lookup_requested = bool(result.intent.entities.get("case_lookup")) or (
            pending_case is not None and self._is_case_lookup_fallback(text)
        )
        request_context = {
            **(request_context or {}),
            "semantic_safety_risk": bool(result.intent.entities.get("semantic_safety_risk")),
            "post_incident_report": bool(result.intent.entities.get("post_incident_report")),
        }

        self._session_contexts[user.session_id] = {
            "session_id": user.session_id,
            "domain": result.intent.classified_domain,
            "last_message": text,
            "active_mission_id": result.mission_id or None,
            # The Core orchestrator is the single owner of intent
            # classification. The API facade must not run a second
            # keyword-based classifier before it reaches the LLM gateway.
            "intent_type": result.intent.entities.get("intent_type"),
            "workflow_id": (result.report or {}).get("workflow_id"),
            "phases_completed": [p.value for p in result.phases_completed],
        }

        report = result.report or {}
        if isinstance(report.get("relevant_memory"), list):
            relevant_memory = report["relevant_memory"]
            knowledge_gate = (
                assess_research_grounding(relevant_memory)
                if profile == "search"
                else assess_grounding(
                    text, relevant_memory, semantic_need=result.intent.entities.get("information_need")
                )
            )
        status = report.get("status", "UNKNOWN")
        execution_results = report.get("execution_results", [])
        if status == "FAILED" and self._report_is_unavailable(execution_results):
            # Un stub ou un connecteur absent n'est pas une panne du service
            # externe : l'action n'était pas disponible pour être exécutée.
            status = "UNAVAILABLE"
            report["status"] = status
        # Le mode invité autorise la conversation, mais jamais l'exécution.
        # Certains classifieurs peuvent conserver une décision d'authentification
        # issue d'un intent ambigu ; une réponse CONVERSATIONAL ne doit toutefois
        # pas être présentée au frontend comme une opération protégée.
        if (
            guest_mode
            and (
                status == "DENIED"
                or (
                    not execution_results
                    and status in {"CONVERSATIONAL", "NEEDS_INFORMATION", "UNAVAILABLE"}
                )
            )
        ):
            result.policy = result.policy.model_copy(
                update={
                    "requires_authentication": False,
                    "requires_confirmation": False,
                    "applied_policies": [
                        *result.policy.applied_policies,
                        "guest-conversation-no-execution",
                    ],
                }
            )
        informational_question = bool(report.get("informational_question"))
        informational_request = bool(report.get("informational_request"))
        # Le cerveau décide si le message porte sur une capacité. Le service
        # ne doit pas transformer une liste de phrases connue en routeur
        # lexical : une formulation nouvelle doit atteindre DialogueLLMAgent,
        # qui peut demander le catalogue via capability_request.
        capability_question = bool(report.get("capability_question")) or (
            str(result.intent.entities.get("information_need") or "none").casefold()
            == "capability"
        )
        dialogue_state = report.get("dialogue_state")
        if knowledge_gate.must_admit_unknown and not dialogue_state:
            dialogue_state = "knowledge_gap"
        alert_mode = bool((request_context or {}).get("alert_mode", False))
        case = report.get("case")
        saved_case = None
        case_persistence_verified = False
        case_updates = self._extract_case_updates(
            text,
            pending_case=pending_case,
            request_context=request_context or {},
        )
        confirmation_binding = next(
            (
                output.get("confirmation_binding")
                for execution in execution_results
                if isinstance(execution, dict)
                and isinstance((output := execution.get("output")), dict)
                and isinstance(output.get("confirmation_binding"), dict)
            ),
            None,
        )

        if status == "NEEDS_INFORMATION" and isinstance(case, dict) and not case_lookup_requested:
            previous_collected = dict(getattr(pending_case, "collected", {}) or {})
            incoming_collected = dict(case.get("collected") or {})
            collected = {**previous_collected, **incoming_collected}
            # A fresh classifier result may omit the durable missing list even
            # though the pending case already contains it.  An empty incoming
            # value must not erase the conversation state.
            if not incoming_collected.get("missing_information") and previous_collected.get("missing_information"):
                collected["missing_information"] = previous_collected["missing_information"]
            collected.update(case_updates.pop("collected", {}) or {})
            # The case is the durable conversation state. Once a user gives
            # a meaningful follow-up, mark only the corresponding field as
            # known; never infer an action or a safety decision here.
            missing = list(collected.get("missing_information") or case.get("missing_information") or [])
            known_fields = set(case_updates) | set(collected.get("known_fields") or [])
            # The classifier and the case schema use a few compatible names
            # for the same datum.  Resolve those aliases centrally so a city,
            # address, or phone supplied by the user is not asked for again.
            known_aliases = {
                "location": {"location", "city_or_location"},
                "city": {"city", "city_or_location"},
                "contact_phone": {"contact_phone", "phone", "telephone"},
            }
            unavailable_fields = set(collected.get("unavailable_fields") or [])
            missing = [
                field for field in missing
                if field not in unavailable_fields
                and not any(field in known_aliases.get(known, {known}) for known in known_fields)
            ]
            collected["known_fields"] = sorted(known_fields)
            collected["missing_information"] = missing
            case_values = {
                **case,
                **case_updates,
                "collected": collected,
                "missing_information": missing,
                "status": CaseStatus.NEEDS_INFORMATION,
                "draft_text": case.get("draft_text") or effective_text,
                "title": case.get("title") or self._case_title(effective_text),
            }
            # The classifier is allowed to return a partial case projection.
            # Never let nulls from that projection erase verified fields from
            # the durable pending case.
            if pending_case is not None:
                for field in (
                    "location", "country", "danger_immediate",
                    "requested_action", "description",
                ):
                    previous_value = getattr(pending_case, field, None)
                    if case_values.get(field) in (None, "") and previous_value not in (None, ""):
                        case_values[field] = previous_value
            if guest_mode:
                now = datetime.now(UTC)
                guest_values = {
                    **case_values,
                    "case_id": pending_case.case_id if pending_case else case_values["case_id"],
                    "user_id": user.user_id,
                    "session_id": user.session_id,
                    "created_at": pending_case.created_at if pending_case else now,
                    "updated_at": now,
                    "draft_document": render_case_document(
                        CaseRecord.model_validate({
                            **case_values,
                            "user_id": user.user_id,
                            "session_id": user.session_id,
                            "created_at": pending_case.created_at if pending_case else now,
                            "updated_at": now,
                        })
                    ),
                }
                saved_case = CaseRecord.model_validate(guest_values)
                self._guest_cases[guest_case_key] = saved_case
                try:
                    persisted_case = await self._case_service.create_or_update(
                        user_id=user.user_id,
                        session_id=user.session_id,
                        values=case_values,
                        existing=pending_case,
                        event={"type": "GUEST_NEEDS_INFORMATION", "message": text},
                    )
                    saved_case = await self._case_service.create_or_update(
                        user_id=user.user_id,
                        session_id=user.session_id,
                        values={
                            "draft_document": render_case_document(persisted_case),
                            "title": persisted_case.title or self._case_title(effective_text),
                        },
                        existing=persisted_case,
                        event={"type": "DRAFT_PREPARED", "document_type": persisted_case.document_type},
                    )
                    self._guest_cases[guest_case_key] = saved_case
                    case_persistence_verified = True
                except Exception:
                    # La réponse reste exploitable avec le cache de session,
                    # mais aucune réussite de persistance n'est annoncée.
                    logger.exception("Persistance du dossier invité indisponible")
            else:
                draft_case = await self._case_service.create_or_update(
                    user_id=user.user_id,
                    session_id=user.session_id,
                    values=case_values,
                    existing=pending_case,
                    event={"type": "NEEDS_INFORMATION", "message": text},
                )
                saved_case = await self._case_service.create_or_update(
                    user_id=user.user_id,
                    session_id=user.session_id,
                    values={
                        "draft_document": render_case_document(draft_case),
                        "title": draft_case.title or self._case_title(effective_text),
                    },
                    existing=draft_case,
                    event={"type": "DRAFT_PREPARED", "document_type": draft_case.document_type},
                )
                case_persistence_verified = True
        elif status in {"WAITING_APPROVAL", "WAITING_HUMAN"}:
            collected = dict(getattr(pending_case, "collected", {}) or {})
            if confirmation_binding is not None:
                collected["pending_action"] = confirmation_binding
            case_values = {
                **case_updates,
                "domain": getattr(pending_case, "domain", None)
                or result.intent.classified_domain
                or "general",
                "title": getattr(pending_case, "title", None)
                or self._case_title(effective_text),
                "description": getattr(pending_case, "description", None)
                or effective_text[:4000],
                "collected": collected,
                "status": CaseStatus.AWAITING_CONFIRMATION,
                "mission_id": result.mission_id or getattr(pending_case, "mission_id", None),
                "next_question": (
                    "Vérifiez l’action affichée, puis confirmez-la si elle est correcte."
                    if confirmation_binding is not None
                    else "Une confirmation explicite est requise avant l’action."
                ),
            }
            if guest_mode and pending_case is not None:
                # Un invité peut arriver jusqu'à un dossier complet en attente,
                # mais ce brouillon reste en mémoire de session et ne devient
                # jamais une action autorisée ni une communication externe.
                now = datetime.now(UTC)
                saved_case = pending_case.model_copy(
                    update={
                        **case_values,
                        "updated_at": now,
                        "events": [
                            *pending_case.events,
                            {"at": now.isoformat(), "type": "AWAITING_CONFIRMATION", "message": text},
                        ],
                    }
                )
                saved_case = saved_case.model_copy(
                    update={"draft_document": render_case_document(saved_case)}
                )
                self._guest_cases[guest_case_key] = saved_case
                try:
                    saved_case = await self._case_service.create_or_update(
                        user_id=user.user_id,
                        session_id=user.session_id,
                        values={
                            **case_values,
                            "draft_document": render_case_document(saved_case),
                        },
                        existing=pending_case,
                        event={"type": "GUEST_AWAITING_CONFIRMATION", "message": text},
                    )
                    self._guest_cases[guest_case_key] = saved_case
                except Exception:
                    logger.exception("Persistance du dossier invité en attente indisponible")
            else:
                saved_case = await self._case_service.create_or_update(
                    user_id=user.user_id,
                    session_id=user.session_id,
                    values=case_values,
                    existing=pending_case,
                    event={
                        "type": "AWAITING_CONFIRMATION",
                        "message": text,
                        "tool_id": confirmation_binding.get("tool_id")
                        if confirmation_binding else None,
                        "operation_hash": confirmation_binding.get("operation_hash")
                        if confirmation_binding else None,
                    },
                )
        elif pending_case and status not in {
            "NEEDS_INFORMATION",
            "AWAITING_CONFIRMATION",
            "CONVERSATIONAL",
            "UNKNOWN",
            "DENIED",
        }:
            saved_case = await self._case_service.create_or_update(
                user_id=user.user_id,
                session_id=user.session_id,
                values={
                    **case_updates,
                    "status": self._case_status_for_report(status),
                    "mission_id": result.mission_id or pending_case.mission_id,
                    "collected": {
                        **dict(getattr(pending_case, "collected", {}) or {}),
                        "pending_action": None,
                    },
                },
                existing=pending_case,
                event={"type": status, "message": text},
            )
        # Pour une demande B-Market, exposer les résultats vérifiés produits
        # par l'agent et non une réponse inventée par le modèle.
        execution_errors = [
            str(item.get("error"))
            for item in execution_results
            if isinstance(item, dict) and item.get("error")
        ]
        waiting_for_user = next(
            (
                (
                    (execution.get("output") or {}).get("next_question")
                    or ((execution.get("output") or {}).get("sub_result") or {}).get("output", {}).get("next_question")
                )
                for execution in execution_results
                if execution.get("waiting_user")
            ),
            None,
        )
        waiting_for_user = waiting_for_user or status in {
            "NEEDS_INFORMATION", "WAITING_APPROVAL", "AWAITING_CONFIRMATION"
        }
        commerce_results: list[dict] = []
        local_places: list[dict] = []
        reminder_results: list[dict] = []
        follow_up_results: list[dict] = []
        for execution in execution_results:
            output = execution.get("output") or {}
            nested = output.get("sub_result", {}).get("output", {})
            tool_result = nested.get("result", {}) if isinstance(nested, dict) else {}
            if result.intent.classified_domain == "commerce":
                # Un tool ou son agent peut contenir un payload de fallback
                # pour le diagnostic; il ne devient jamais un résultat métier
                # si l'étape d'exécution a échoué.
                if execution.get("success") is not True:
                    continue
                products = (
                    nested.get("results")
                    or tool_result.get("data", {}).get("products", [])
                    or output.get("results")
                    or []
                )
                if isinstance(products, list):
                    commerce_results.extend(p for p in products if isinstance(p, dict))
            candidates = output.get("results")
            if not isinstance(candidates, list) and isinstance(nested, dict):
                candidates = nested.get("results")
            if isinstance(candidates, list) and output.get("city") == "Goma":
                local_places.extend(p for p in candidates if isinstance(p, dict))
            reminder = nested.get("reminder") if isinstance(nested, dict) else None
            if not isinstance(reminder, dict):
                reminder = output.get("reminder")
            if isinstance(reminder, dict):
                reminder_results.append(reminder)
            follow_up = nested.get("follow_up") if isinstance(nested, dict) else None
            if not isinstance(follow_up, dict):
                follow_up = output.get("follow_up")
            if isinstance(follow_up, dict):
                follow_up_results.append(follow_up)
        data = {"execution_results": execution_results}
        data["request_context"] = merged_context["request_context"]
        data["relevant_memory"] = relevant_memory
        data["conversation_profile"] = profile
        if profile == "search":
            data["research_sources"] = research_sources(relevant_memory)
        data["plan_source"] = report.get("plan_source", "unknown")
        data["plan_rationale"] = report.get("plan_rationale", "")
        if informational_question or informational_request:
            data["action_not_requested"] = True
        if dialogue_state:
            data["dialogue_state"] = dialogue_state
        if alert_mode:
            data["alert_mode"] = True
        if saved_case is not None:
            data["case"] = saved_case.model_dump(mode="json")
        elif isinstance(case, dict):
            data["case"] = case
        elif pending_case is not None and pending_case.status in {
            CaseStatus.DRAFT,
            CaseStatus.NEEDS_INFORMATION,
            CaseStatus.AWAITING_CONFIRMATION,
        }:
            data["case"] = pending_case.model_dump(mode="json")
        if situation_service is not None and saved_case is not None and not guest_mode:
            situation_state = await situation_service.get_for_case(
                saved_case.case_id,
                user.user_id,
            )
        if situation_state is not None:
            data["situation_state"] = situation_state.model_dump(mode="json")
        if waiting_for_user:
            data["waiting_for_user"] = True
        commerce_payloads: list[dict] = []
        for execution in execution_results:
            output = execution.get("output") or {}
            nested = output.get("sub_result", {}).get("output", {})
            payload_result = nested.get("result", {}) if isinstance(nested, dict) else {}
            payload = payload_result.get("data") if isinstance(payload_result, dict) else None
            if isinstance(payload, dict):
                commerce_payloads.append(payload)
        if commerce_payloads:
            data["commerce"] = commerce_payloads[-1]
        if commerce_results:
            data["products"] = commerce_results
        if follow_up_results:
            data["follow_ups"] = follow_up_results

        reply = compose_reply(
            domain=result.intent.classified_domain,
            risk=result.intent.risk_level.value,
            mission_id=result.mission_id or None,
            status=status,
            allowed=result.policy.allowed,
            reason=result.policy.reason,
            requires_confirmation=(
                result.policy.requires_confirmation if status != "CONVERSATIONAL" else False
            ),
            agents=[agent.agent_id for agent in result.routed_agents],
            tasks_executed=int(report.get("tasks_executed", 0)),
            waiting_for_user=str(waiting_for_user) if waiting_for_user else None,
            products=commerce_results,
            local_places=local_places,
            reminders=reminder_results,
            follow_ups=follow_up_results,
            errors=execution_errors,
            user_text=text,
            fallback_mode=(
                self._llm_provider is None
                or self._llm_provider.provider_name == "heuristic"
                or bool(getattr(getattr(self._llm_provider, "last_response", None), "fallback", False))
            ),
        )

        llm_cognition_enabled = bool(
            self._dialogue_llm is not None
            and self._dialogue_llm.provider_name != "heuristic"
        )
        execution_state = build_execution_state(
            requested=bool(result.intent.entities.get("action_requested")),
            routed_agent_ids=[agent.agent_id for agent in result.routed_agents],
            execution_results=execution_results,
            verified_results={
                "products": commerce_results,
                "local_places": local_places,
                "reminders": reminder_results,
                "follow_ups": follow_up_results,
            },
        )
        data["execution_state"] = execution_state
        if not llm_cognition_enabled:
            # Le mode local peut maintenir un dialogue court et amical, mais
            # ne prend jamais de décision métier et ne confirme aucune action.
            conversation_only = status == "CONVERSATIONAL" and not bool(
                result.intent.entities.get("action_requested")
            )
            reply = (
                compose_offline_conversation_reply(text)
                if conversation_only
                else LLM_UNAVAILABLE_MESSAGE
            )

        last_llm_response = getattr(self._llm_provider, "last_response", None)
        intelligence = {
            "provider": getattr(last_llm_response, "provider", None)
            or (self._llm_provider.provider_name if self._llm_provider else "heuristic"),
            "fallback": (
                self._llm_provider is None
                or self._llm_provider.provider_name == "heuristic"
                or bool(getattr(last_llm_response, "fallback", False))
            ),
        }
        # Le LLM formule toute communication utilisateur. L'orchestrateur
        # transmet l'état vérifié; il ne réécrit plus les alertes, dossiers,
        # résultats ou indisponibilités avec des phrases métier codées en dur.
        if (
            llm_cognition_enabled
        ):
            # A deterministic question may remain in the internal report for
            # persistence/backward compatibility. It is not dialogue output:
            # do not pass its wording to the LLM for it to repeat.
            dialogue_case = data.get("case")
            if isinstance(dialogue_case, dict):
                dialogue_case = {
                    key: value
                    for key, value in dialogue_case.items()
                    if key not in {"next_question", "clarification_question"}
                }
            catalog = compact_capability_catalog(build_capability_catalog(
                agent_registry=self._orchestrator.agent_registry,
                tool_registry=self._orchestrator.tool_registry,
                connect_service=self._connect_service,
                user_id=user.user_id,
                platform_capabilities=[
                    {
                        "id": "conversation",
                        "name": "Conversation TESS",
                        "description": "Répondre à l'utilisateur avec le fournisseur LLM runtime.",
                        "status": "ONLINE" if llm_cognition_enabled else "UNAVAILABLE",
                        "available_for_real_execution": llm_cognition_enabled,
                    },
                    {
                        "id": "case_tracking",
                        "name": "Dossiers de suivi",
                        "description": (
                            "Créer et retrouver un dossier lié à un problème ou une demande. "
                            "Conserver les faits recueillis, les informations manquantes, le statut "
                            "et l'historique, sous le compte de l'utilisateur. La création du dossier "
                            "ne le transmet pas automatiquement à un service externe."
                        ),
                        "status": "ONLINE",
                        "available_for_real_execution": True,
                    },
                    {
                        "id": "knowledge_retrieval",
                        "name": "Recherche de connaissances",
                        "description": "Rechercher des informations vérifiées dans la mémoire/RAG lorsque le contexte le nécessite.",
                        "status": "ONLINE" if callable(retrieve_memory) else "UNAVAILABLE",
                        "available_for_real_execution": callable(retrieve_memory),
                    },
                ],
            ), domain=result.intent.classified_domain, query=text)
            requested_capability = str(
                result.intent.entities.get("requested_action") or ""
            ).strip()
            initial_capability_resolution = (
                resolve_capability_request(
                    catalog,
                    {"capability": requested_capability, "goal": text},
                )
                if result.intent.entities.get("action_requested") and requested_capability
                else None
            )
            if initial_capability_resolution is not None:
                data["capability_resolution"] = initial_capability_resolution
            last_response = getattr(self._llm_provider, "last_response", None)
            missing_information = (
                (dialogue_case or {}).get("collected", {}).get("missing_information", [])
                if isinstance(dialogue_case, dict)
                else []
            )
            execution_state = build_execution_state(
                requested=bool(result.intent.entities.get("action_requested")),
                catalog=catalog,
                routed_agent_ids=[agent.agent_id for agent in result.routed_agents],
                capability_resolution=initial_capability_resolution,
                execution_results=execution_results,
                verified_results={
                    "products": commerce_results,
                    "local_places": local_places,
                    "reminders": reminder_results,
                    "follow_ups": follow_up_results,
                },
            )
            data["execution_state"] = execution_state
            self_knowledge = build_self_knowledge(
                provider=getattr(last_response, "provider", None) or self._dialogue_llm.provider_name,
                model=getattr(last_response, "model", None),
                state=status,
                catalog=catalog,
                expose_capabilities=bool(
                    capability_question or informational_request or safety_follow_up
                ),
                verified_results={
                    "products": commerce_results,
                    "local_places": local_places,
                    "reminders": reminder_results,
                    "follow_ups": follow_up_results,
                },
                execution_results=execution_results,
                execution_state=execution_state,
                unknown=[
                    *execution_errors,
                    *missing_information,
                    *list(knowledge_gate.missing_topics),
                ],
                verified_knowledge=relevant_memory,
            )
            # The model may answer simple identity questions from these
            # verified runtime facts even when the vector search has no hit.
            # Store facts as evidence; the model still writes every sentence.
            if result.intent.entities.get("information_scope") == "identity":
                identity = self_knowledge.get("IDENTITY")
                if isinstance(identity, dict) and identity:
                    relevant_memory = [
                        *relevant_memory,
                        {
                            "id": "runtime:tess.runtime.identity",
                            "content": json.dumps(identity, ensure_ascii=False),
                            "metadata": {
                                "knowledge_id": "tess.runtime.identity",
                                "knowledge_status": "active",
                                "source_type": "runtime_authoritative",
                                "verification_status": "verified",
                                "category": "identity",
                            },
                        },
                    ]
                    knowledge_gate = assess_grounding(
                        text,
                        relevant_memory,
                        semantic_need=result.intent.entities.get("information_need"),
                    )
                    data["relevant_memory"] = relevant_memory
                    data["knowledge_gate"] = knowledge_gate.as_context()
            # Conserver l'état transmis au cerveau dans la trace de réponse
            # permet au frontend et à l'audit de vérifier que TESS n'a pas
            # répondu depuis un simple prompt générique.
            data["self_knowledge"] = self_knowledge
            data["capability_question"] = capability_question
            data["information_need"] = result.intent.entities.get("information_need", "none")
            data["information_scope"] = result.intent.entities.get("information_scope", "none")
            dialogue_history = data["request_context"].get("conversation_history", [])
            dialogue_history_summary = data["request_context"].get("conversation_summary", "")
            dialogue_outcome = {
                "status": status,
                "mission_id": result.mission_id or None,
                "history_dependent": bool(
                    data["request_context"].get("history_dependent", False)
                ),
                "case": dialogue_case,
                "situation_state": (
                    situation_state.model_dump(mode="json")
                    if situation_state is not None else None
                ),
                "waiting_for_user": bool(waiting_for_user),
                "missing_information": (
                    (dialogue_case or {}).get("collected", {}).get("missing_information", [])
                    if isinstance(dialogue_case, dict)
                    else list(knowledge_gate.missing_topics)
                    if knowledge_gate.must_admit_unknown
                    else []
                ),
                "informational_question": informational_question,
                "informational_request": informational_request,
                "capability_question": capability_question,
                "information_need": data["information_need"],
                "information_scope": data["information_scope"],
                "information_query": result.intent.entities.get("information_query"),
                "capability_resolution": initial_capability_resolution,
                "requires_confirmation": result.policy.requires_confirmation,
                "tasks_executed": int(report.get("tasks_executed", 0)),
                "errors": execution_errors,
                "verified_results": {
                    "products": commerce_results,
                    "local_places": local_places,
                    "reminders": reminder_results,
                    "follow_ups": follow_up_results,
                },
                "relevant_memory": relevant_memory,
                "knowledge_gate": knowledge_gate.as_context(),
                "authoritative_runtime": data.get("authoritative_runtime", []),
                "self_knowledge": self_knowledge,
                "semantic_safety_risk": bool(result.intent.entities.get("semantic_safety_risk")),
                "execution_state": execution_state,
                "ecosystem_registry": ecosystem_context,
                "coordination_response": data["request_context"].get("coordination_response"),
                "external_action_executed": bool(
                    status in {"SUCCEEDED", "COMPLETED"}
                    and execution_results
                    and all(
                        item.get("success") is True
                        for item in execution_results
                        if isinstance(item, dict)
                    )
                ),
            }
            precomputed_answer = self._reusable_classifier_answer(
                result.intent.entities,
                profile=profile,
                dialogue_state=dialogue_state,
                history=dialogue_history,
                history_summary=dialogue_history_summary,
                outcome=dialogue_outcome,
            )
            decision = await self._dialogue_llm.decide(
                text,
                history=dialogue_history,
                history_summary=dialogue_history_summary,
                context={
                    "locale": user.locale,
                    "timezone": user.timezone,
                    "mode": (
                        profile if profile != "normal"
                        else data["request_context"].get("mode", "assistant")
                    ),
                    "dialogue_state": dialogue_state,
                    "conversation_summary": data["request_context"].get("conversation_summary", ""),
                    "history_dependent": data["request_context"].get("history_dependent", False),
                    "_precomputed_answer": precomputed_answer,
                    "outcome": dialogue_outcome,
                },
                capabilities=catalog,
                on_token=(request_context or {}).get("token_callback"),
            )
            internal_resolution = await resolve_internal_requests(
                knowledge_request=(getattr(decision, "knowledge_request", None) if decision else None),
                memory_request=(getattr(decision, "memory_request", None) if decision else None),
                context_request=(getattr(decision, "context_request", None) if decision else None),
                current_memory=relevant_memory,
                current_context={
                    "pending_case": dialogue_case,
                    "pending_case_summary": self._case_summary_view(dialogue_case),
                    "situation_state": (
                        situation_state.model_dump(mode="json")
                        if situation_state is not None else None
                    ),
                    "request_context": data["request_context"],
                    "execution_state": execution_state,
                },
                retrieve_memory=(
                    (lambda *, query, top_k=5: retrieve_memory(
                        user_id=user.user_id, query=query, top_k=top_k
                    ))
                    if callable(retrieve_memory)
                    else None
                ),
                retrieve_documents=(
                    (lambda *, request: self._rag.document_view(tenant_id=user.user_id, request=request))
                    if self._rag is not None else None
                ),
            )
            for lookup_round in range(2):
                if internal_resolution.get("status") == "not_requested":
                    break
                if internal_resolution.get("status") != "not_requested":
                    data["internal_request_resolution"] = internal_resolution
                    followup_memory = relevant_memory[:5]
                    if profile == "search":
                        evidence = internal_resolution.get("requests", {}).get("knowledge", {}).get("evidence", [])
                        relevant_memory = [*evidence, *relevant_memory]
                        knowledge_gate = assess_research_grounding(relevant_memory)
                        data["relevant_memory"] = relevant_memory
                        data["research_sources"] = research_sources(relevant_memory)
                        if not knowledge_gate.must_admit_unknown and dialogue_state == "knowledge_gap":
                            dialogue_state = None
                    if internal_resolution.get("has_verified_data"):
                        data["knowledge_request_satisfied"] = bool(
                            internal_resolution.get("requests", {}).get("knowledge", {}).get("evidence")
                            and (profile != "search" or not knowledge_gate.must_admit_unknown)
                        )
                    # A request is a bounded information lookup, not an action.
                    # One follow-up is enough to let the LLM formulate the answer
                    # from verified state without opening a recursive tool loop.
                    second = await self._dialogue_llm.decide(
                        text,
                        history=data["request_context"].get("conversation_history", []),
                        history_summary=data["request_context"].get("conversation_summary", ""),
                        context={
                            "locale": user.locale,
                            "timezone": user.timezone,
                            "mode": profile if profile != "normal" else data["request_context"].get("mode", "assistant"),
                            "dialogue_state": dialogue_state,
                            "history_dependent": data["request_context"].get("history_dependent", False),
                            "outcome": {
                                "status": status,
                                "internal_request_resolution": internal_resolution,
                                # Les résultats demandés figurent déjà dans la vue
                                # bornée internal_request_resolution.
                                "relevant_memory": followup_memory,
                                "knowledge_gate": knowledge_gate.as_context(),
                                "verified_results": {},
                                "execution_state": execution_state,
                                "missing_information": [],
                                "errors": execution_errors,
                            },
                        },
                        capabilities=catalog,
                        on_token=(request_context or {}).get("token_callback"),
                    )
                    if second is not None:
                        decision = second
                    next_requests = {
                        "knowledge_request": (
                            getattr(decision, "knowledge_request", None) if decision else None
                        ),
                        "memory_request": (
                            getattr(decision, "memory_request", None) if decision else None
                        ),
                        "context_request": (
                            getattr(decision, "context_request", None) if decision else None
                        ),
                    }
                    if lookup_round == 0 and any(
                        isinstance(value, dict) and bool(value)
                        for value in next_requests.values()
                    ):
                        internal_resolution = await resolve_internal_requests(
                            **next_requests,
                            current_memory=relevant_memory,
                            current_context={
                                "pending_case": dialogue_case,
                                "pending_case_summary": self._case_summary_view(dialogue_case),
                                "situation_state": (
                                    situation_state.model_dump(mode="json")
                                    if situation_state is not None else None
                                ),
                                "request_context": data["request_context"],
                                "execution_state": execution_state,
                            },
                            retrieve_memory=(
                                (lambda *, query, top_k=5: retrieve_memory(
                                    user_id=user.user_id, query=query, top_k=top_k
                                ))
                                if callable(retrieve_memory)
                                else None
                            ),
                            retrieve_documents=(
                                (lambda *, request: self._rag.document_view(
                                    tenant_id=user.user_id, request=request
                                ))
                                if self._rag is not None
                                else None
                            ),
                        )
                        continue
                    break
            # Le modèle peut demander une capacité abstraite sans connaître
            # les identifiants internes. Le registry est interrogé seulement
            # dans ce cas, puis un unique passage complémentaire reçoit les
            # correspondances bornées ou l'indisponibilité vérifiée.
            capability_request = getattr(decision, "capability_request", None) if decision else None
            if isinstance(capability_request, dict):
                capability_resolution = resolve_capability_request(
                    catalog,
                    capability_request,
                )
                data["capability_resolution"] = capability_resolution
                followup_knowledge = build_self_knowledge(
                    provider=getattr(last_response, "provider", None) or self._dialogue_llm.provider_name,
                    model=getattr(last_response, "model", None),
                    state=status,
                    catalog=catalog,
                    expose_capabilities=True,
                    verified_results={
                        "capability_resolution": capability_resolution,
                    },
                    execution_results=execution_results,
                    execution_state=build_execution_state(
                        requested=True,
                        catalog=catalog,
                        routed_agent_ids=[agent.agent_id for agent in result.routed_agents],
                        capability_resolution=capability_resolution,
                        execution_results=execution_results,
                    ),
                    unknown=(
                        ["capability_unavailable"]
                        if capability_resolution.get("status") == "capability_unavailable"
                        else []
                    ),
                )
                followup_context = {
                    "locale": user.locale,
                    "timezone": user.timezone,
                    "mode": profile if profile != "normal" else data["request_context"].get("mode", "assistant"),
                    "dialogue_state": dialogue_state,
                    "history_dependent": data["request_context"].get("history_dependent", False),
                    "outcome": {
                        "status": status,
                        "mission_id": result.mission_id or None,
                        "capability_question": True,
                        "informational_request": True,
                        "capability_resolution": capability_resolution,
                        "self_knowledge": followup_knowledge,
                        "verified_results": {},
                        "execution_state": data["execution_state"],
                        "missing_information": [],
                        "errors": execution_errors,
                    },
                }
                # Une capacité explicitement résolue comme indisponible ne
                # mérite pas un second tour qui pourrait réouvrir la collecte
                # du dossier. La première décision est déjà reformulée avec
                # l'état vérifié et doit rester la réponse finale du tour.
                if capability_resolution.get("status") != "capability_unavailable":
                    second = await self._dialogue_llm.decide(
                        text,
                        history=data["request_context"].get("conversation_history", []),
                        history_summary=data["request_context"].get("conversation_summary", ""),
                        context=followup_context,
                        capabilities=catalog,
                        on_token=(request_context or {}).get("token_callback"),
                    )
                    if second is not None:
                        decision = second
            ecosystem_resolution: dict = {}
            if decision is not None and self._ecosystem is not None:
                existing_case = saved_case or pending_case
                ecosystem_needs = getattr(decision, "ecosystem_needs", []) or []
                required_capabilities = [
                    str(item.get("capability") or "").strip()
                    for item in ecosystem_needs[:8]
                    if isinstance(item, dict) and str(item.get("capability") or "").strip()
                ] if isinstance(ecosystem_needs, list) else []
                if required_capabilities and existing_case is None:
                    # Persist the case before creating coordination plans. A
                    # retry can then discover this same case and let
                    # create_plan reuse its case/capability/territory tuple.
                    # The digest avoids putting report text in a dedupe key.
                    fingerprint = hashlib.sha256(
                        f"{user.user_id}\0{user.session_id}\0{text}".encode("utf-8")
                    ).hexdigest()
                    dedupe_key = f"ecosystem-intake:{fingerprint}"
                    existing_case = await self._case_service.find_by_dedupe(
                        user_id=user.user_id,
                        dedupe_key=dedupe_key,
                        session_id=user.session_id,
                    )
                    if existing_case is None:
                        existing_case = await self._case_service.create_or_update(
                            user_id=user.user_id,
                            session_id=user.session_id,
                            values={
                                "type": "incident",
                                "title": "Demande de coordination",
                                "description": text,
                                "status": CaseStatus.DRAFT,
                                "required_capabilities": required_capabilities,
                                "dedupe_key": dedupe_key,
                            },
                            event={
                                "type": "ECOSYSTEM_REQUEST_RECEIVED",
                                "request_id": trace.request_id,
                            },
                        )
                    saved_case = existing_case
                ecosystem_resolution = await self._resolve_ecosystem_needs(
                    decision=decision,
                    user_id=user.user_id,
                    case_id=existing_case.case_id if existing_case is not None else None,
                    message=text,
                )
                if ecosystem_resolution:
                    data["ecosystem_resolution"] = ecosystem_resolution
                    # Une situation nécessitant le registre devient un CASE
                    # opérationnel même lorsqu'aucun acteur n'est trouvé.
                    service_gaps = ecosystem_resolution.get("service_gaps", [])
                    verified_actors = ecosystem_resolution.get("verified_actors", [])
                    verified_organizations = ecosystem_resolution.get("verified_organizations", [])
                    coordination_plans = ecosystem_resolution.get("coordination_plans", [])
                    existing_case = saved_case or pending_case
                    case_values = {
                        "description": text,
                        "title": (existing_case.title if existing_case else None) or "Situation à coordonner",
                        "status": (
                            CaseStatus.NEEDS_INFORMATION
                            if service_gaps
                            else (existing_case.status if existing_case else CaseStatus.DRAFT)
                        ),
                        "required_capabilities": [
                            str(item.get("capability"))
                            for item in (getattr(decision, "ecosystem_needs", []) or [])
                            if isinstance(item, dict) and item.get("capability")
                        ] or [
                            str(item.get("capability")) for item in service_gaps if item.get("capability")
                        ],
                        "actors_found": verified_actors,
                        "actors_missing": service_gaps,
                        "situation_context": {
                            "source": "llm_ecosystem_resolution",
                            "request_id": trace.request_id,
                            "mode": data["request_context"].get("mode", "assistant"),
                            "verified_organizations": verified_organizations,
                            "coordination_plans": coordination_plans,
                        },
                    }
                    saved_case = await self._case_service.create_or_update(
                        user_id=user.user_id,
                        session_id=user.session_id,
                        values=case_values,
                        existing=existing_case,
                        event={
                            "type": "ECOSYSTEM_RESOLVED",
                            "actors_found": len(verified_actors),
                            "service_gaps": len(service_gaps),
                        },
                    )
                    if self._coordination is not None:
                        attached_plans = []
                        for plan in coordination_plans:
                            request_id = plan.get("request_id") if isinstance(plan, dict) else None
                            if not request_id:
                                continue
                            attached = await self._coordination.attach_case(
                                str(request_id), user.user_id, saved_case.case_id
                            )
                            if attached is not None:
                                attached_plans.append(attached.public_payload())
                        if attached_plans:
                            ecosystem_resolution["coordination_plans"] = attached_plans
                            saved_case = await self._case_service.create_or_update(
                                user_id=user.user_id,
                                session_id=user.session_id,
                                values={
                                    "situation_context": {
                                        **saved_case.situation_context,
                                        "coordination_plans": attached_plans,
                                    }
                                },
                                existing=saved_case,
                                event={"type": "COORDINATION_CASE_ATTACHED", "plans": len(attached_plans)},
                            )
                    data["case"] = saved_case.model_dump(mode="json")
                    if situation_service is not None and not guest_mode:
                        situation_state = await situation_service.get_for_case(
                            saved_case.case_id,
                            user.user_id,
                        )
                        if situation_state is not None:
                            data["situation_state"] = situation_state.model_dump(mode="json")
                    # Second cognitive pass: the first pass identifies the
                    # need; this pass receives only verified registry results
                    # and formulates the user-facing conclusion.
                    second_context = {
                        "locale": user.locale,
                        "timezone": user.timezone,
                        "mode": data["request_context"].get("mode", "assistant"),
                        "dialogue_state": dialogue_state,
                        "outcome": {
                            "status": status,
                            "mission_id": result.mission_id or None,
                            "ecosystem_resolution": ecosystem_resolution,
                            "coordination_response": data["request_context"].get("coordination_response"),
                            "case": dialogue_case,
                            "situation_state": (
                                situation_state.model_dump(mode="json")
                                if situation_state is not None else None
                            ),
                            "waiting_for_user": bool(waiting_for_user),
                            "missing_information": [],
                            "errors": execution_errors,
                            "verified_results": {},
                        },
                    }
                    second = await self._dialogue_llm.decide(
                        text,
                        history=data["request_context"].get("conversation_history", []),
                        history_summary=data["request_context"].get("conversation_summary", ""),
                        context=second_context,
                        capabilities=catalog,
                        on_token=(request_context or {}).get("token_callback"),
                    )
                    if second is not None:
                        decision = second
            if decision is not None and decision.answer.strip():
                if knowledge_gate.must_admit_unknown and not data.get("knowledge_request_satisfied"):
                    decision = decision.model_copy(update={
                        "answer": safe_unknown_answer(knowledge_gate),
                        "needs_clarification": True,
                        "missing": list(knowledge_gate.missing_topics),
                    })
                data["dialogue_decision"] = decision.model_dump()
                intelligence["dialogue_structured"] = True
                # Le dossier unique conserve aussi la prochaine étape que le
                # modèle vient de choisir. Le tour suivant reprend ce suivi
                # sans reconstruire un questionnaire ni lancer une action.
                if (
                    saved_case is not None
                    and decision.needs_clarification
                    and saved_case.status in {
                        CaseStatus.DRAFT,
                        CaseStatus.NEEDS_INFORMATION,
                        CaseStatus.AWAITING_CONFIRMATION,
                    }
                ):
                    next_question = decision.question or decision.answer.strip()
                    if next_question != saved_case.next_question:
                        saved_case = await self._case_service.create_or_update(
                            user_id=user.user_id,
                            session_id=user.session_id,
                            values={"next_question": next_question},
                            existing=saved_case,
                            event={
                                "type": "DIALOGUE_NEXT_STEP_SELECTED",
                                "question_recorded": True,
                            },
                        )
                        data["case"] = saved_case.model_dump(mode="json")
                reply = decision.answer.strip()
            else:
                # Le fournisseur peut être configuré mais indisponible
                # (quota, réseau, timeout). Ne pas présenter ce cas comme une
                # réponse LLM réussie et ne jamais inventer un résultat.
                intelligence["fallback"] = True
                reply = (
                    safe_unknown_answer(knowledge_gate)
                    if knowledge_gate.must_admit_unknown
                    else (
                        "TESS est temporairement indisponible : le LLM n’a pas pu formuler "
                        "la réponse. Aucune action externe n’a été exécutée par cette réponse."
                    )
                    )
        blocked_action = bool(
            execution_state.get("requested")
            and not execution_state.get("available")
            and not execution_state.get("executed")
        )
        if blocked_action and saved_case is not None:
            saved_case = await self._case_service.create_or_update(
                user_id=user.user_id,
                session_id=user.session_id,
                values={
                    "status": CaseStatus.UNAVAILABLE,
                    "next_question": None,
                    "submission_status": "NOT_SENT",
                },
                existing=saved_case,
                event={
                    "type": "CAPABILITY_UNAVAILABLE",
                    "requested": True,
                    "executed": False,
                    "verified": False,
                },
            )
            if guest_mode:
                self._guest_cases[guest_case_key] = saved_case
            data["case"] = saved_case.model_dump(mode="json")
        case_for_reply = saved_case or pending_case
        if case_lookup_requested and case_for_reply is not None:
            # Une consultation est strictement en lecture : le payload doit
            # exposer le dossier trouvé, jamais la projection temporaire que
            # le classifieur aurait pu produire pour le texte de la question.
            data["case"] = case_for_reply.model_dump(mode="json")
            reply = self._case_lookup_reply(case_for_reply)
            waiting_for_user = False
            data.pop("waiting_for_user", None)
        elif saved_case is not None and saved_case.status in {
            CaseStatus.DRAFT,
            CaseStatus.NEEDS_INFORMATION,
            CaseStatus.AWAITING_CONFIRMATION,
        }:
            # Le code est annoncé à la création. Les tours suivants doivent
            # rester conversationnels : répéter le préambule administratif à
            # chaque réponse donne l'impression que TESS recrée le dossier.
            if pending_case is None:
                if saved_case.domain in {"safety", "emergency"} and saved_case.danger_immediate is True:
                    reply = self._initial_safety_guidance(reply)
                if case_persistence_verified:
                    reply = self._case_confirmation_reply(saved_case, reply)
                else:
                    reply = (
                        f"{reply.strip()} Je n’ai pas pu conserver ce dossier durablement ; "
                        "aucune transmission externe n’a été effectuée."
                    ).strip()
        data["intelligence"] = intelligence
        reply = compact_user_reply(
            reply,
            # Une première intake de sécurité contient l'aide immédiate, la
            # prochaine question et la référence durable du dossier. Ne pas
            # couper cette référence à la limite conversationnelle standard.
            max_chars=(
                800
                if data.get("information_need") in {"knowledge", "capability"}
                else 420
                if saved_case is not None
                and pending_case is None
                and (
                    saved_case.domain in {"safety", "emergency"}
                    or saved_case.document_type == "security_report"
                )
                else 260
            ),
        )

        self._schedule_memory_persistence(
            user_id=user.user_id,
            session_id=user.session_id,
            request_id=trace.request_id,
            user_text=text,
            assistant_text=reply,
            status=status,
        )

        if guest_mode:
            self._guest_histories[guest_case_key] = (
                conversation_history
                + [
                    {"role": "user", "content": text[:4000]},
                    {"role": "assistant", "content": reply[:4000]},
                ]
            )[-8:]

        return ChatMessageResponse(
            request_id=trace.request_id,
            session_id=user.session_id,
            reply=reply,
            intent_domain=result.intent.classified_domain,
            mission_id=result.mission_id or None,
            requires_confirmation=(
                result.policy.requires_confirmation if status != "CONVERSATIONAL" else False
            ),
            requires_user_input=bool(waiting_for_user),
            policy=result.policy.model_dump(),
            data=data,
        )

    async def _resolve_ecosystem_needs(
        self,
        *,
        decision: object,
        user_id: str,
        case_id: str | None,
        message: str,
    ) -> dict:
        """Resolve les besoins proposés par le LLM via le registre vérifié."""
        needs = getattr(decision, "ecosystem_needs", []) or []
        if not isinstance(needs, list):
            return {}
        resolved: list[dict] = []
        resolved_organizations: list[dict] = []
        coordination_plans: list[dict] = []
        gaps: list[dict] = []
        for raw in needs[:8]:
            if not isinstance(raw, dict):
                continue
            capability = str(raw.get("capability") or "").strip()
            if not capability:
                continue
            territory = raw.get("territory")
            responsibility = raw.get("responsibility")
            actors = await self._ecosystem.find_capable_actors(
                tenant_id=user_id,
                capability=capability,
                territory=str(territory) if territory else None,
                responsibility=str(responsibility) if responsibility else None,
            )
            organizations = await self._ecosystem.find_capable_organizations(
                tenant_id=user_id,
                capability=capability,
                territory=str(territory) if territory else None,
            )
            if actors:
                resolved.extend({
                    "actor_id": actor.actor_id,
                    "display_name": actor.display_name,
                    "actor_type": actor.actor_type,
                    "responsibilities": actor.responsibilities,
                    "capabilities": actor.capabilities,
                    "territories": actor.territories,
                    "channels": [channel.channel for channel in actor.channels if channel.verified and channel.available],
                    "verification": actor.identity_status.value,
                } for actor in actors[:20])
                if self._coordination is not None:
                    plan = await self._coordination.create_plan(
                        user_id=user_id,
                        case_id=case_id,
                        capability=capability,
                        territory=str(territory) if territory else None,
                        message=message,
                    )
                    coordination_plans.append(plan.public_payload())
            if organizations:
                resolved_organizations.extend({
                    "organization_id": organization.organization_id,
                    "name": organization.name,
                    "organization_type": organization.organization_type,
                    "capabilities": organization.capabilities,
                    "territories": organization.territory_ids,
                    "channels": [
                        channel.channel
                        for channel in organization.channels
                        if channel.verified and channel.available
                    ],
                    "verification": organization.status.value,
                } for organization in organizations[:20])
            if actors or organizations:
                continue
            gap = await self._ecosystem.ensure_service_gap(
                tenant_id=user_id,
                case_id=case_id,
                capability=capability,
                territory=str(territory) if territory else None,
                priority=str(raw.get("priority") or "P2"),
                context={"responsibility": responsibility, "source": "llm_ecosystem_need"},
            )
            gaps.append(gap.model_dump(mode="json"))
        if not resolved and not resolved_organizations and not gaps:
            return {}
        return {
            "verified_actors": resolved,
            "verified_organizations": resolved_organizations,
            "coordination_plans": coordination_plans,
            "service_gaps": gaps,
        }

    def _schedule_memory_persistence(
        self,
        *,
        user_id: str,
        session_id: str,
        request_id: str,
        user_text: str,
        assistant_text: str,
        status: str,
    ) -> None:
        """Persist a scoped turn asynchronously through the configured vector store.

        Embedding and pgvector writes must not add another provider round-trip
        to the user-visible response. The task is still real persistence: any
        failure is logged and never presented as a successful memory write.
        """
        # La conversation complète est déjà sauvegardée par le service de
        # session. L'index sémantique sert à retrouver des faits utiles, pas à
        # vectoriser chaque salutation ou acquiescement. Cela évite un appel
        # embeddings externe pour ``salut`` et réduit la contention fournisseur.
        if not self._should_index_memory(user_text=user_text, status=status):
            return
        try:
            task = asyncio.create_task(
                self._persist_memory_turn(
                    user_id=user_id,
                    session_id=session_id,
                    request_id=request_id,
                    user_text=user_text,
                    assistant_text=assistant_text,
                    status=status,
                )
            )
        except RuntimeError:
            # There is no running loop in a synchronous test/maintenance call.
            return
        self._memory_tasks.add(task)
        task.add_done_callback(self._memory_tasks.discard)

    @staticmethod
    def _should_index_memory(*, user_text: str, status: str) -> bool:
        """Décide si un tour mérite une recherche sémantique durable."""
        if not user_text.strip():
            return False
        if status != "CONVERSATIONAL":
            return True
        # Les tours courts restent dans ConversationService. L'index
        # sémantique reçoit seulement les tours assez riches pour justifier
        # un embedding, selon une limite structurelle et non linguistique.
        return len(user_text.strip()) >= 80

    async def _persist_memory_turn(
        self,
        *,
        user_id: str,
        session_id: str,
        request_id: str,
        user_text: str,
        assistant_text: str,
        status: str,
    ) -> None:
        try:
            vector_store = self._orchestrator.memory.vector
            content = (
                f"Utilisateur: {user_text.strip()}\n"
                f"TESS: {assistant_text.strip()}"
            )[:6000]
            await vector_store.upsert(
                VectorDocument(
                    id=f"turn:{request_id}",
                    namespace=f"tenant:{user_id}",
                    content=content,
                    metadata={
                        "source": "conversation",
                        "user_id": user_id,
                        "session_id": session_id,
                        "request_id": request_id,
                        "status": status,
                    },
                )
            )
        except Exception as exc:
            logger.warning("Persistance mémoire vectorielle différée échouée: %s", exc)

    @staticmethod
    def _select_conversation_context(
        history: list[dict[str, str]],
        summary: str,
        text: str,
    ) -> tuple[list[dict[str, str]], str]:
        """Conserve le contexte immédiat sans confondre mémoire et preuve.

        Les deux derniers tours permettent les relances naturelles (« et le
        numéro ? », « pourquoi faire ? »). Le résumé ancien reste réservé aux
        références explicites afin d'éviter qu'un ancien sujet contamine une
        nouvelle demande.
        """
        if not history or OrchestratorService._history_is_requested(text):
            return history, summary
        return history[-2:], ""

    @staticmethod
    def _history_is_requested(text: str) -> bool:
        """Détecte une référence conversationnelle explicite, pas une intention."""
        normalized = " ".join(str(text or "").casefold().split())
        return bool(re.search(
            r"\b(?:rappelle|historique|notre conversation|ce sujet|ce qu'on|"
            r"ce que l'on|cela|ça|ca|venions|précédent|precedent|plus haut|"
            r"de quoi|pourquoi|et maintenant|et après|et apres|dossier|"
            r"signalement|faits vérifiés|faits verifies)\b",
            normalized,
        ))

    @staticmethod
    def _case_status_for_report(status: str) -> CaseStatus:
        mapping = {
            "SUCCEEDED": CaseStatus.SUCCEEDED,
            "COMPLETED": CaseStatus.SUCCEEDED,
            "FAILED": CaseStatus.FAILED,
            "UNAVAILABLE": CaseStatus.UNAVAILABLE,
            "CANCELLED": CaseStatus.CANCELLED,
            "WAITING_APPROVAL": CaseStatus.AWAITING_CONFIRMATION,
            "AUTHORIZED": CaseStatus.AUTHORIZED,
            "RUNNING": CaseStatus.RUNNING,
        }
        return mapping.get(status, CaseStatus.FAILED)

    @staticmethod
    def _report_is_unavailable(execution_results: object) -> bool:
        if not isinstance(execution_results, list) or not execution_results:
            return False
        failed = [item for item in execution_results if isinstance(item, dict) and item.get("success") is not True]
        if not failed:
            return False
        return any(
            (isinstance(item.get("output"), dict) and item["output"].get("stub") is True)
            or "non implémenté" in str(item.get("error", "")).casefold()
            or "unavailable" in str(item.get("error", "")).casefold()
            for item in failed
        )

    @staticmethod
    def _case_confirmation_reply(case: CaseRecord, answer: str) -> str:
        """Keep case persistence out of the natural user-facing sentence.

        The durable case and its identifier remain available in the structured
        response data and dedicated case endpoints. Appending an administrative
        confirmation to every safety answer interrupted the dialogue and made
        TESS sound like a form instead of an attentive assistant.
        """
        del case  # The structured response already carries the persisted case.
        return answer.strip()

    @staticmethod
    def _initial_safety_guidance(answer: str) -> str:
        """Add one discreet, non-localized safety instruction on first intake."""
        guidance = (
            "Ne prenez aucun risque pour me répondre. Si vous pouvez agir discrètement "
            "sans vous exposer, cherchez une aide locale de confiance ; sinon ne faites "
            "rien qui révèle votre présence."
        )
        return f"{guidance} {answer.strip()}".strip()

    @staticmethod
    def _is_case_lookup_fallback(text: str) -> bool:
        """Validate a read-only case reference when the model omits its marker."""
        normalized = re.sub(r"\s+", " ", text.casefold()).strip()
        has_case_reference = bool(re.search(r"\b(?:dossier|case|signalement)\b", normalized))
        has_read_request = bool(
            re.search(r"\b(?:où|ou|quel|quelle|code|statut|état|etat|retrouver|voir)\b", normalized)
        )
        return has_case_reference and has_read_request

    @staticmethod
    def _is_hypothetical_safety_question(text: str) -> bool:
        from core.intelligence.agents.intent_classifier import IntentClassifierLLM

        return IntentClassifierLLM._is_hypothetical_safety_question(text)

    @staticmethod
    def _case_lookup_reply(case: CaseRecord) -> str:
        status_labels = {
            CaseStatus.DRAFT: "en brouillon",
            CaseStatus.NEEDS_INFORMATION: "en attente d’informations",
            CaseStatus.AWAITING_CONFIRMATION: "en attente de confirmation",
            CaseStatus.AUTHORIZED: "autorisé",
            CaseStatus.RUNNING: "en cours",
            CaseStatus.SUCCEEDED: "traité",
            CaseStatus.FAILED: "échoué",
            CaseStatus.UNAVAILABLE: "indisponible",
            CaseStatus.CANCELLED: "annulé",
            CaseStatus.ASSIGNED: "affecté",
            CaseStatus.ESCALATED: "escaladé",
            CaseStatus.RESOLVED: "résolu",
            CaseStatus.REOPENED: "rouvert",
        }
        label = status_labels.get(case.status, str(case.status))
        return (
            f"Votre dossier {case.case_id} est {label}. "
            "Il est conservé dans TESS ; aucun envoi externe n’est confirmé."
        )

    @staticmethod
    def _case_title(text: str) -> str:
        normalized = text.strip().replace("\n", " ")
        return (normalized[:120] or "Dossier TESS").capitalize()

    @staticmethod
    def _extract_case_updates(
        text: str,
        *,
        pending_case: object | None,
        request_context: dict,
    ) -> dict:
        """Extrait uniquement des faits de suivi déterministes pour le dossier.

        Cette extraction ne décide jamais d'une action. Elle évite seulement de
        perdre les champs explicitement fournis après une question de TESS,
        notamment « RDC, Goma, je confirme ».
        """
        normalized = re.sub(r"\s+", " ", text.strip(), flags=re.UNICODE)
        folded = normalized.casefold()
        updates: dict[str, object] = {}

        # Un utilisateur peut honnêtement ne pas connaître sa localisation.
        # Enregistrer cette impossibilité évite de redemander le même champ à
        # chaque tour; cela ne transforme pas l'absence de lieu en lieu connu.
        if (
            pending_case is not None
            and re.search(
                r"\b(?:je\s+sais\s+pas|je\s+ne\s+sais\s+pas|"
                r"je\s+n['’]ai\s+aucune\s+idée|je\s+ne\s+connais\s+pas\s+l['’]?endroit|"
                r"impossible\s+de\s+savoir\s+où)\b",
                folded,
            )
            and any(
                field in set((getattr(pending_case, "collected", {}) or {}).get("missing_information") or [])
                for field in ("location", "city_or_location")
            )
        ):
            updates.setdefault("collected", {})
            unavailable = set(updates["collected"].get("unavailable_fields") or [])
            unavailable.add("location")
            updates["collected"]["unavailable_fields"] = sorted(unavailable)

        country_match = re.search(
            r"\b(rdc|république démocratique du congo|republique democratique du congo|congo)\b",
            folded,
        )
        if country_match:
            updates["country"] = normalized[country_match.start():country_match.end()]

        city_match = re.search(
            r"\b(goma|kinshasa|bukavu|lubumbashi|bunia)\b",
            folded,
        )
        # Keep a city as a separate fact when the same message contains a
        # neighbourhood/address.  Otherwise a later "la ville de Goma"
        # would overwrite the more precise "Kasika avenue Kabega".
        explicit_place_match = re.search(
            r"\b(?:quartier|secteur)\s+([^,.;!?]+)|"
            r"\b(?:à|a)\s+l['’]adresse\s+(?:c['’]est\s+|est\s+)?([^,.;!?]+)|"
            r"\badresse\s+(?:c['’]est\s+|est\s+)([^,.;!?]+)",
            normalized,
            flags=re.IGNORECASE,
        )
        current_location = str(getattr(pending_case, "location", "") or "").strip()
        if city_match and not explicit_place_match and not current_location:
            updates["location"] = normalized[city_match.start():city_match.end()]
        elif city_match:
            updates.setdefault("collected", {})
            updates["collected"]["city"] = normalized[city_match.start():city_match.end()]
            updates["collected"].setdefault("known_fields", []).append("city")

        # Une adresse de sécurité ne se limite pas à une ville connue. Le
        # dossier doit conserver le lieu réellement fourni (« quartier Kasika
        # avenue Kabega ») sans demander à l'utilisateur de le répéter.
        address_match = re.search(
            r"\b(?:dans\s+le\s+quartier|dans\s+le\s+secteur|le\s+quartier|le\s+secteur|"
            r"à\s+l['’]?adresse|a\s+l['’]?adresse|adresse\s+(?:c['’]?est|c\s+est|est)|avenue|rue)\s+([^,.;!?]+)",
            normalized,
            flags=re.IGNORECASE,
        )
        if address_match:
            candidate = address_match.group(1).strip(" \t\n-")
            if candidate:
                updates["location"] = candidate

        phone_match = re.search(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)", normalized)
        if phone_match:
            phone = re.sub(r"\D", "", phone_match.group(0))
            if 8 <= len(phone) <= 15:
                updates.setdefault("collected", {})
                updates["collected"]["contact_phone"] = phone_match.group(0).strip()
                updates["collected"].setdefault("known_fields", []).append("contact_phone")

        # Les personnes exposées font partie du dossier, mais ne sont pas un
        # champ d'action. On les conserve comme fait déclaré et on retire
        # uniquement la question people_affected lorsque le message le dit.
        people_match = re.search(
            r"\b(?:avec|et avec|accompagn[ée]e? de)\s+(?:mon|ma|mes)\s+([^,.!?]+)"
            r"|\b(?:mon|ma|mes)\s+(fille|fils|enfant|enfants|bébé|bebe)\b",
            normalized,
            flags=re.IGNORECASE,
        )
        if people_match:
            person = next((item for item in people_match.groups() if item), "personne concernée")
            updates.setdefault("collected", {})
            updates["collected"]["people_affected"] = person.strip()
            updates["collected"].setdefault("known_fields", []).append("people_affected")

        danger_match = re.search(
            r"\b(?:oui\s+)?(?:le\s+)?danger\s+"
            r"(?P<negative>n['’]est\s+pas\s+|n\s+est\s+pas\s+)?"
            r"(?:(?:est)\s+)?(?:immédiat|immediat)\b",
            folded,
        )
        if danger_match:
            updates["danger_immediate"] = not bool(danger_match.group("negative"))
        elif re.search(r"\b(?:oui|yes)\s+(?:le\s+)?danger\s+(?:immédiat|immediat|immediate)\b|\b(?:oui|yes)\s+(?:immédiat|immediat|immediate)\b", folded):
            updates["danger_immediate"] = True
        elif re.search(r"\b(?:non|no)\s+(?:le\s+)?danger\s+n['’]?est\s+pas\s+(?:immédiat|immediat|immediate)\b|\b(?:non|no)\s+pas\s+(?:immédiat|immediat|immediate)\b", folded):
            updates["danger_immediate"] = False
        elif re.search(
            r"\b(?:je\s+suis\s+en\s+danger|en\s+danger|kidnap\w*|enlev\w*|"
            r"séquestr\w*|sequestr\w*|enferm\w*|reten\w*|contre\s+mon\s+gr[eé]|"
            r"ne\s+peux\s+pas\s+parler|surveill\w*|besoin\s+d['’]?aide\s+urgente)\b",
            folded,
        ):
            # Une déclaration explicite de danger est déjà un fait fourni par
            # l'utilisateur : ne lui redemande pas mécaniquement si le danger
            # est immédiat. Cela reste une déclaration, jamais une autorisation
            # d'action externe.
            updates["danger_immediate"] = True
            updates.setdefault("collected", {})
            updates["collected"]["danger_immediate_source"] = "explicit_user_report"
        elif request_context.get("semantic_safety_risk"):
            updates["danger_immediate"] = True
            updates.setdefault("collected", {})
            updates["collected"]["danger_immediate_source"] = "semantic_user_report"
        elif request_context.get("post_incident_report"):
            # The user explicitly says the immediate danger has ended. Keep
            # that fact in the operational case without turning it into a
            # claim that any authority was contacted.
            updates["danger_immediate"] = False
            updates.setdefault("collected", {})
            updates["collected"]["danger_immediate_source"] = "user_safe_now"

        action_match = re.search(
            r"(?:seulement|juste)\s+(?:enregistrer|documenter)|"
            r"enregistrer\s+les\s+faits|documenter\s+les\s+faits",
            folded,
        )
        coordination_match = re.search(
            r"demander\s+une\s+coordination|demander\s+de\s+l['’]aide|"
            r"prévenir\s+(?:quelqu'un|quelqu’un)|prevenir\s+quelqu'un",
            folded,
        )
        if action_match or coordination_match:
            updates.setdefault("collected", {})
            updates["collected"]["requested_action"] = (
                "document" if action_match else "coordination"
            )
            updates["collected"].setdefault("known_fields", []).append("requested_action")

        if bool(request_context.get("confirmed")) or re.search(
            r"\bje\s+confirme\b|\bconfirmation\s+explicite\b", folded
        ):
            updates["collected"] = {"confirmation_received": True}

        if pending_case is not None:
            current = getattr(pending_case, "collected", {}) or {}
            if current or "collected" in updates:
                updates["collected"] = {
                    **current,
                    **(updates.get("collected") or {}),
                }
            # Follow-up text is a user claim about the existing case. Preserve
            # it as a fact for the LLM and the audit trail, but do not parse it
            # into an action or treat it as proof of anything.
            if len(normalized) >= 12 and not re.fullmatch(
                r"(?:rdc|congo|goma|kinshasa|bukavu|lubumbashi|bunia|oui|non|je confirme|confirmation)[\s,!.?]*",
                folded,
            ):
                updates["description"] = normalized
                updates.setdefault("collected", {})
                updates["collected"]["facts"] = [
                    *list((updates["collected"].get("facts") or current.get("facts") or [])),
                    normalized,
                ]
        return updates

    async def get_context(self, session_id: str) -> dict | None:
        return self._session_contexts.get(session_id)

    async def list_cases(self, user_id: str) -> list[dict]:
        cases = await self._case_service.list_for_user(user_id)
        situation_service = getattr(self._case_service, "situation_service", None)
        states = {
            state.case_id: state.model_dump(mode="json")
            for state in await situation_service.list_for_user(user_id)
        } if situation_service is not None else {}
        return [
            {**case.model_dump(mode="json"), "situation_state": states.get(case.case_id)}
            for case in cases
        ]

    async def get_case(self, case_id: str, user_id: str) -> dict | None:
        case = await self._case_service.get(case_id, user_id)
        if case is None:
            return None
        payload = case.model_dump(mode="json")
        situation_service = getattr(self._case_service, "situation_service", None)
        state = (
            await situation_service.get_for_case(case.case_id, user_id)
            if situation_service is not None else None
        )
        payload["situation_state"] = state.model_dump(mode="json") if state else None
        return payload

    async def list_missions(
        self, status: ApiMissionStatus | None = None, *, user_id: str | None = None
    ) -> list[MissionSchema]:
        core_status = api_status_to_core(status) if status else None
        missions = self._orchestrator.mission_system.list_missions(
            core_status, user_id=user_id
        )
        return [mission_to_schema(m) for m in missions]

    async def get_mission(
        self, mission_id: str, *, user_id: str | None = None
    ) -> MissionSchema | None:
        mission = (
            self._orchestrator.mission_system.get_for_user(mission_id, user_id)
            if user_id is not None
            else self._orchestrator.mission_system.get(mission_id)
        )
        if mission is None:
            return None
        return mission_to_schema(mission)

    async def create_mission(
        self,
        title: str,
        description: str,
        priority: ApiMissionPriority,
        assigned_agents: list[str],
        trace: TraceContext,
        user_id: str,
    ) -> MissionSchema:
        core_trace = CoreTraceContext(
            request_id=trace.request_id,
            correlation_id=trace.correlation_id,
        )
        mission = await self._orchestrator.mission_system.create(
            CreateMissionInput(
                title=title,
                description=description,
                # Cette route ne reçoit pas d'intention validée. Ne déduis
                # donc jamais un scénario métier depuis le texte brut.
                type=MissionType.GENERAL,
                priority=api_priority_to_core(priority),
                user_id=user_id,
                intent_id=f"int_{uuid4().hex[:8]}",
                agents=assigned_agents,
                trace=core_trace,
            )
        )
        return mission_to_schema(mission)

    async def update_mission_status(
        self, mission_id: str, status: ApiMissionStatus, *, user_id: str | None = None
    ) -> MissionSchema | None:
        mission = await self._orchestrator.mission_system.update_status(
            mission_id, api_status_to_core(status), user_id=user_id
        )
        if mission is None:
            return None
        return mission_to_schema(mission)

    async def delete_mission(self, mission_id: str, *, user_id: str | None = None) -> bool:
        return await self._orchestrator.mission_system.delete(mission_id, user_id=user_id)

    async def health(self) -> dict:
        agents = self._orchestrator.agent_registry.list_available()
        missions = self._orchestrator.mission_system.list_missions()
        return {
            "status": "ONLINE",
            "backend": "core/orchestrator",
            "missions_count": len(missions),
            "active_sessions": len(self._session_contexts),
            "agents_registered": len(agents),
        }
