"""Adaptateur Orchestrator — TessOrchestrator + Context/Intent engines."""

from __future__ import annotations

from datetime import UTC, datetime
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
from core.api.services.response_composer import compose_reply
from core.context.engine import ContextEngine
from core.intent.engine import IntentEngine
from core.mission.models import CreateMissionInput
from core.mission.system import infer_mission_type
from core.orchestrator.orchestrator import ProcessMessageInput, TessOrchestrator
from core.types.common import TraceContext as CoreTraceContext


class OrchestratorService:
    """Façade API — pipeline Context/Intent/Workflow via TessOrchestrator."""

    def __init__(
        self,
        orchestrator: TessOrchestrator,
        context_engine: ContextEngine | None = None,
        intent_engine: IntentEngine | None = None,
    ) -> None:
        self._orchestrator = orchestrator
        self._context_engine = context_engine or ContextEngine()
        self._intent_engine = intent_engine or IntentEngine()
        self._session_contexts: dict[str, dict] = {}

    @property
    def core(self) -> TessOrchestrator:
        return self._orchestrator

    async def process_message(
        self,
        text: str,
        user: UserContext,
        trace: TraceContext,
        authorization: str | None = None,
    ) -> ChatMessageResponse:
        if self._context_engine.get(user.session_id) is None:
            self._context_engine.create_default(
                session_id=user.session_id,
                user_id=user.user_id,
                permissions=user.permissions,
            )

        resolved_text, references = self._context_engine.resolve_references(
            user.session_id, text
        )
        intent_result = self._intent_engine.classify(
            text, resolved_text=resolved_text
        )
        tess_ctx = self._context_engine.assemble(user.session_id)
        merged_context = {
            **(tess_ctx.model_dump(mode="json") if tess_ctx else {}),
            "roles": user.roles,
            "permissions": user.permissions,
            "intent": intent_result.model_dump(mode="json"),
            "resolved_references": [r.model_dump(mode="json") for r in references],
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
                text=text,
                session_id=user.session_id,
                user_id=user.user_id,
                trace=core_trace,
                context=merged_context,
                authorization=authorization,
            )
        )

        self._session_contexts[user.session_id] = {
            "session_id": user.session_id,
            "domain": result.intent.classified_domain,
            "last_message": text,
            "active_mission_id": result.mission_id or None,
            "intent_type": intent_result.intent_type,
            "workflow_id": intent_result.suggested_workflow,
            "phases_completed": [p.value for p in result.phases_completed],
        }

        report = result.report or {}
        status = report.get("status", "UNKNOWN")
        # Pour une demande B-Market, exposer les résultats vérifiés produits
        # par l'agent et non une réponse inventée par le modèle.
        execution_results = report.get("execution_results", [])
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
        commerce_results: list[dict] = []
        for execution in execution_results:
            output = execution.get("output") or {}
            nested = output.get("sub_result", {}).get("output", {})
            tool_result = nested.get("result", {}) if isinstance(nested, dict) else {}
            products = (
                nested.get("results")
                or tool_result.get("data", {}).get("products", [])
                or output.get("results")
                or []
            )
            if isinstance(products, list):
                commerce_results.extend(p for p in products if isinstance(p, dict))
        data = {"execution_results": execution_results}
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

        reply = compose_reply(
            domain=result.intent.classified_domain,
            risk=result.intent.risk_level.value,
            mission_id=result.mission_id or None,
            status=status,
            allowed=result.policy.allowed,
            reason=result.policy.reason,
            requires_confirmation=result.policy.requires_confirmation,
            agents=[agent.agent_id for agent in result.routed_agents],
            tasks_executed=int(report.get("tasks_executed", 0)),
            waiting_for_user=str(waiting_for_user) if waiting_for_user else None,
            products=commerce_results,
        )

        return ChatMessageResponse(
            request_id=trace.request_id,
            session_id=user.session_id,
            reply=reply,
            intent_domain=result.intent.classified_domain,
            mission_id=result.mission_id or None,
            requires_confirmation=result.policy.requires_confirmation,
            requires_user_input=bool(waiting_for_user),
            policy=result.policy.model_dump(),
            data=data,
        )

    async def get_context(self, session_id: str) -> dict | None:
        return self._session_contexts.get(session_id)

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
                type=infer_mission_type(description),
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
