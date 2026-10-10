"""Tests Memory, Context, Intent et Workflow engines."""

from __future__ import annotations

import pytest

from core.agents.stubs import register_demo_agents
from core.context.engine import ContextEngine
from core.intent.engine import IntentEngine
from core.memory import MemorySystem
from core.orchestrator.orchestrator import ProcessMessageInput, create_tess_core
from core.registry.agent_registry import AgentRegistry
from core.types.common import RiskLevel, TraceContext
from core.types.context_models import IntentSeverity
from workflows.engine import WorkflowEngine, StepStatus


class TestMemorySystem:
    def test_user_bank_separation(self) -> None:
        mem = MemorySystem()
        mem.user.set_preference("u1", "locale", "fr-CD")
        with pytest.raises(PermissionError):
            mem.user.set_preference("u1", "account_balance", 100)

    def test_institutional_isolation(self) -> None:
        mem = MemorySystem()
        mem.institutional.bank.set("bank_001", "balance", 5000)
        mem.institutional.university.set("univ_001", "grades", {"math": 15})
        mem.institutional.city.set("goma", "services", ["fire"])
        assert mem.institutional.bank.get("bank_001", "balance") == 5000
        assert mem.institutional.university.get("univ_001", "grades")["math"] == 15
        assert mem.institutional.city.get("goma", "services") == ["fire"]


class TestContextEngine:
    def test_session_context_isolated_by_user(self) -> None:
        engine = ContextEngine(MemorySystem())
        engine.create_default("shared-session", "user-a")
        assert engine.get("shared-session", "user-a") is not None
        assert engine.get("shared-session", "user-b") is None

    def test_live_context_keeps_only_recent_turns(self) -> None:
        mem = MemorySystem()
        engine = ContextEngine(mem)
        engine.create_default("bounded-session", "user-a")
        for index in range(20):
            engine.record_turn("bounded-session", "user", f"message-{index}")

        context = engine.assemble("bounded-session", "user-a")
        assert context is not None
        assert len(context.conversation.turns) == 12
        assert context.conversation.turns[0].content == "message-8"

    def test_resolve_la_bas(self) -> None:
        mem = MemorySystem()
        engine = ContextEngine(mem)
        engine.create_default("s1", "u1")
        engine.update_screen(
            "s1",
            displayed_destination={"label": "Hôpital Heal Africa", "lat": -1.68, "lon": 29.23},
        )
        enriched, refs = engine.resolve_references("s1", "Emmène-moi là-bas")
        assert "Heal Africa" in enriched
        assert len(refs) == 1
        assert refs[0].resolved_to == "displayed_destination"

    def test_resolve_appelle_le(self) -> None:
        mem = MemorySystem()
        engine = ContextEngine(mem)
        engine.create_default("s1", "u1")
        engine.record_turn(
            "s1",
            "assistant",
            "Voici le responsable.",
            entities={"person": {"name": "M. Kabila", "phone": "+243700000"}},
        )
        _, refs = engine.resolve_references("s1", "Appelle-le")
        assert refs
        assert refs[0].value["name"] == "M. Kabila"

    def test_assemble_context(self) -> None:
        mem = MemorySystem()
        engine = ContextEngine(mem)
        engine.create_default("s1", "u1", permissions=["location:read"])
        ctx = engine.assemble("s1")
        assert ctx is not None
        assert ctx.permissions == ["location:read"]
        assert ctx.geo is not None


class TestIntentEngine:
    def test_fire_incident(self) -> None:
        engine = IntentEngine()
        result = engine.classify("Il y a un incendie dans une maison")
        assert result.intent_type == "report_emergency"
        assert result.risk_level == RiskLevel.CRITICAL
        assert result.severity == IntentSeverity.EMERGENCY
        assert result.suggested_workflow == "fire_incident"
        assert "fire-agent" in result.required_agents

    def test_banking_query(self) -> None:
        engine = IntentEngine()
        result = engine.classify("Quel est mon solde bancaire ?")
        assert result.classified_domain == "banking"
        assert result.requires_confirmation is True

    def test_local_goma_query_routes_to_local_knowledge_agent(self) -> None:
        result = IntentEngine().classify("Où se trouve le quartier Katindo à Goma ?")
        assert result.intent_type == "local_place_query"
        assert result.classified_domain == "local_knowledge"
        assert result.required_agents == ["local-knowledge-agent"]

    def test_explicit_call_wins_over_follow_up_location(self) -> None:
        result = IntentEngine().classify(
            "Appelle la police maintenant\nPrécisions utilisateur : RDC, Goma, je confirme"
        )
        assert result.intent_type == "call_contact"
        assert result.requires_confirmation is True


class TestWorkflowEngine:
    def test_all_workflows_loaded(self) -> None:
        engine = WorkflowEngine()
        assert set(engine.list_workflows()) == {
            "fire_incident",
            "medical_emergency",
            "traffic_query",
            "abuse_report",
            "navigation",
            "home_automation",
            "banking_query",
        }

    def test_parallel_levels_fire(self) -> None:
        engine = WorkflowEngine()
        wf = engine.get_workflow("fire_incident")
        assert wf is not None
        levels = engine.build_task_graph(wf)
        assert len(levels) >= 1
        assert levels[0][0] == "classify"

    def test_execute_fire_incident(self) -> None:
        engine = WorkflowEngine()
        result = engine.execute_sync(
            "fire_incident",
            {"permissions": ["location:read"]},
            auto_confirm=True,
        )
        # auto_confirm authorizes the attempt, but the local handler is not a
        # real emergency provider and must therefore fail honestly.
        assert result.status == "FAILED"
        assert result.step_results["classify"].status == StepStatus.SUCCESS
        assert result.step_results["alert"].status == StepStatus.FAILED

    @pytest.mark.asyncio
    async def test_medical_conditional_step(self) -> None:
        engine = WorkflowEngine()
        result = await engine.execute(
            "medical_emergency",
            {"permissions": ["location:read"], "symptoms": ["chest_pain"]},
            auto_confirm=True,
        )
        assert result.status == "FAILED"
        assert "request_ambulance" in result.step_results
        assert result.step_results["request_ambulance"].status == StepStatus.FAILED


class TestOrchestratorPipeline:
    @pytest.fixture
    def registry(self) -> AgentRegistry:
        reg = AgentRegistry()
        register_demo_agents(reg)
        return reg

    @pytest.mark.asyncio
    async def test_fire_workflow_pipeline(self, registry: AgentRegistry) -> None:
        orchestrator = create_tess_core(registry)
        trace = TraceContext(request_id="req_pipe", correlation_id="corr_pipe")
        result = await orchestrator.process_message(
            ProcessMessageInput(
                text="Il y a un incendie dans une maison à Goma",
                session_id="sess_pipe",
                user_id="user_pipe",
                trace=trace,
                context={
                    "permissions": ["location:read", "notification:send"],
                    "roles": ["user", "emergency_operator"],
                },
            )
        )

        # A provider outage must never let the lexical fallback create a fire
        # mission. Safety intake is deterministic and fail-closed; the next
        # model pass can reason after the missing facts are collected.
        assert result.intent.classified_domain == "safety"
        assert result.intent.entities["action_requested"] is False
        assert result.mission_id == ""

    def test_geo_memory_hydrated(self) -> None:
        mem = MemorySystem()
        count = mem.geo.hydrate_from_local_graph()
        assert count >= 6
        goma = mem.geo.lookup("Goma")
        assert goma is not None
        assert goma.get("name") == "Goma"
