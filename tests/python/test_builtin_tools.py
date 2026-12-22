from __future__ import annotations

import asyncio
import pytest

from agents.base.agent import AgentHandleInput
from agents.canonical.agents import CITY_AGENT, SUPPORT_AGENT, CanonicalAgent
from core.cases import CaseService
from core.city.service import CityKnowledgeService
from core.events.bus import AsyncEventBus
from core.knowledge.local_graph import GomaLocalGraph
from core.knowledge.rag import KnowledgeChunk
from core.registry.builtin_tools import register_city_tools, register_support_tools
from core.registry.tool_registry import InMemoryToolRegistry
from core.tasks.followups import FollowUpService


def test_city_tool_uses_local_graph_provenance_and_does_not_invent_places():
    async def run():
        registry = InMemoryToolRegistry()
        city = CityKnowledgeService(GomaLocalGraph(seed=True))
        assert register_city_tools(registry, city=city) == 1
        result = await registry.execute_async(
            "search_place",
            "user-1",
            {"query": "Katindo"},
            agent_id="city-agent",
            permissions=["geo:read"],
        )
        assert result["status"] == "SUCCESS"
        assert result["verified"] is True
        assert result["mode"] == "LOCAL_CORE"
        assert result["data"]["knowledge_mode"] == "PHASE0_SEED"
        assert result["data"]["real_time"] is False
        assert result["data"]["places"]
        assert all(place["sources"] for place in result["data"]["places"])

        missing = await registry.execute_async(
            "search_place",
            "user-1",
            {"query": "lieu totalement absent"},
            agent_id="city-agent",
            permissions=["geo:read"],
        )
        assert missing["status"] == "UNAVAILABLE"
        assert missing["verified"] is False
        assert missing["error_code"] == "NOT_FOUND_IN_LOCAL_KNOWLEDGE"

    asyncio.run(run())


def test_city_agent_creates_private_idempotent_draft_without_claiming_submission(tmp_path):
    async def run():
        registry = InMemoryToolRegistry()
        case_service = CaseService(path=tmp_path / "city-cases.json")
        city = CityKnowledgeService(GomaLocalGraph(seed=True))
        register_city_tools(registry, city=city, case_service=case_service)
        agent = CanonicalAgent(_definition=CITY_AGENT.definition, _tool_registry=registry)
        args = {
            "incident_type": "route_dangerous",
            "title": "Route endommagée",
            "description": "Un nid-de-poule important près de Katindo.",
            "location": "Katindo, Goma",
            "priority": "P2",
        }
        context = {
            "capability": "city.report_draft",
            "tool_arguments": args,
            "user_id": "citizen-1",
            "user_permissions": ["case:create", "incident:create"],
            "session_id": "session-city-1",
            "idempotency_key": "mission-city-1:report-draft",
        }
        result = await agent.handle(
            AgentHandleInput(
                intent="Préparer le signalement de la route",
                mission_id="mission-city-1",
                context=context,
            )
        )

        assert result.status == "COMPLETED"
        assert "n'a pas été transmis" in result.message
        case = result.output["result"]["data"]["case"]
        assert case["domain"] == "city"
        assert case["status"] == "DRAFT"
        assert case["submission_status"] == "NOT_SENT"
        assert case["user_id"] == "citizen-1"
        assert await case_service.get(case["case_id"], "another-citizen") is None

        replay = await registry.execute_async(
            "city.report_draft",
            "citizen-1",
            args,
            agent_id="city-agent",
            permissions=["case:create", "incident:create"],
            execution_context={
                "session_id": "session-city-1",
                "idempotency_key": "mission-city-1:report-draft",
            },
        )
        assert replay["data"]["case"]["case_id"] == case["case_id"]
        assert len(await case_service.list_for_user("citizen-1")) == 1

    asyncio.run(run())


class FakeRag:
    async def retrieve(self, *, tenant_id: str, query: str, top_k: int = 5):
        assert tenant_id == "user-1"
        assert query == "où trouver l'aide"
        assert top_k == 2
        return [
            KnowledgeChunk(
                content="Guide d'aide",
                source_id="guide-1",
                source_type="guide",
                citation="Guide TESS, section 1",
                metadata={"verification_status": "verified"},
            )
        ]


def test_support_tools_use_user_scoped_services_and_validated_registry(tmp_path):
    async def run():
        event_bus = AsyncEventBus()
        case_service = CaseService(path=tmp_path / "cases.json")
        followups = FollowUpService(event_bus, path=tmp_path / "followups.json")
        registry = InMemoryToolRegistry()
        register_support_tools(
            registry,
            case_service=case_service,
            followups=followups,
            rag=FakeRag(),
        )
        common = {
            "agent_id": "support-agent",
            "permissions": [
                "support:read", "case:read", "case:create", "case:update", "followups:create",
            ],
        }
        try:
            agent = CanonicalAgent(_definition=SUPPORT_AGENT.definition, _tool_registry=registry)
            agent_result = await agent.handle(
                AgentHandleInput(
                    intent="Créer un dossier d'aide",
                    mission_id="mission-1",
                    context={
                        "capability": "case.create",
                        "tool_arguments": {
                            "title": "Aide",
                            "description": "Besoin d'orientation",
                            "domain": "support",
                        },
                        "user_id": "user-1",
                        "user_permissions": common["permissions"],
                        "session_id": "session-1",
                        "idempotency_key": "task-1",
                    },
                )
            )
            assert agent_result.status == "COMPLETED"
            created = agent_result.output["result"]
            case = created["data"]["case"]
            assert created["verified"] is True
            assert case["user_id"] == "user-1"
            assert case["session_id"] == "session-1"
            repeated = await registry.execute_async(
                "case.create",
                "user-1",
                {"title": "Aide", "description": "Besoin d'orientation", "domain": "support"},
                execution_context={"session_id": "session-1", "idempotency_key": "task-1"},
                **common,
            )
            assert repeated["data"]["case"]["case_id"] == case["case_id"]
            assert len((await case_service.get(case["case_id"], "user-1")).events) == 1

            hidden = await registry.execute_async(
                "case.get", "user-2", {"case_id": case["case_id"]}, **common
            )
            assert hidden["data"]["case"] is None

            updated = await registry.execute_async(
                "case.add_event",
                "user-1",
                {"case_id": case["case_id"], "details": {"note": "Précision fournie"}},
                execution_context={"idempotency_key": "event-1"},
                **common,
            )
            assert updated["data"]["case"]["events"][-1]["idempotency_key"] == "event-1"

            follow_up = await registry.execute_async(
                "follow_up.create",
                "user-1",
                {"case_id": case["case_id"], "description": "Vérifier la réponse"},
                execution_context={"idempotency_key": "follow-up-task-1"},
                **common,
            )
            assert follow_up["data"]["follow_up"]["case_id"] == case["case_id"]
            repeated_follow_up = await registry.execute_async(
                "follow_up.create",
                "user-1",
                {"case_id": case["case_id"], "description": "Vérifier la réponse"},
                execution_context={"idempotency_key": "follow-up-task-1"},
                **common,
            )
            assert (
                repeated_follow_up["data"]["follow_up"]["follow_up_id"]
                == follow_up["data"]["follow_up"]["follow_up_id"]
            )

            knowledge = await registry.execute_async(
                "search_knowledge",
                "user-1",
                {"query": "où trouver l'aide", "top_k": 2},
                **common,
            )
            assert knowledge["data"]["chunks"][0]["source_id"] == "guide-1"

            with pytest.raises(PermissionError):
                await registry.execute_async(
                    "case.get",
                    "user-1",
                    {"case_id": case["case_id"]},
                    agent_id="city-agent",
                    permissions=common["permissions"],
                )
            with pytest.raises(ValueError, match="longueur maximale"):
                await registry.execute_async(
                    "case.get",
                    "user-1",
                    {"case_id": "x" * 129},
                    **common,
                )
        finally:
            await followups.close()

    asyncio.run(run())
