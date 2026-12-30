"""Contrat du registre métier canonique."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from agents.canonical import CALL_AGENT, CANONICAL_AGENTS
from agents.base.agent import AgentDefinition, AgentHandleInput
from agents.canonical.agents import CanonicalAgent
from agents.base.registry import InMemoryAgentRegistry
from agents.extensions import validate_registered_agent_contracts
from core.types.common import ToolDefinition
from core.registry.tool_registry import InMemoryToolRegistry
from core.events.bus import AsyncEventBus, EventType
from core.config.settings import PlatformSettings
from core.cases import CaseService, CaseStatus
from core.integrations.connect import ConnectService, get_connect_service
from core.intelligence.capabilities import (
    bound_capability_catalog,
    build_capability_catalog,
    compact_capability_catalog,
)
from core.intelligence.agents.dialogue import DialogueLLMAgent
from core.intelligence.providers.heuristic import HeuristicLLMProvider
from bootstrap import EXPECTED_AGENT_COUNT, bootstrap_platform


def test_canonical_registry_has_five_specialized_business_agents():
    assert EXPECTED_AGENT_COUNT == 5
    assert [agent.definition.id for agent in CANONICAL_AGENTS] == [
        "support-agent", "city-agent", "market-agent", "bank-agent", "call-agent"
    ]


def test_capability_context_budget_keeps_valid_json_and_best_match():
    catalog = {
        "agents": [
            {"id": "best-match", "description": "x" * 6000},
            {"id": "lower-match", "description": "secondary"},
        ],
        "tools": [{"id": "tool-a", "description": "tool details"}],
        "rules": {"authorization": "Server-side permissions remain authoritative."},
    }

    bounded = bound_capability_catalog(catalog, max_chars=1600)
    encoded = json.dumps(bounded, ensure_ascii=False, separators=(",", ":"))

    assert len(encoded) <= 1600
    assert json.loads(encoded) == bounded
    assert bounded["context_truncated"] is True
    assert bounded["agents"][0]["id"] == "best-match"
    assert len(catalog["agents"][0]["description"]) == 6000


def test_platform_bootstrap_applies_configured_autonomy_budget(monkeypatch):
    from core.config import get_settings
    from bootstrap import shutdown_platform

    monkeypatch.setenv("TESS_AUTONOMY_MAX_STEPS", "9")
    monkeypatch.setenv("TESS_AUTONOMY_MAX_PARALLEL_STEPS", "2")
    monkeypatch.setenv("TESS_AUTONOMY_MAX_RUNTIME_SECONDS", "75")
    monkeypatch.setenv("TESS_AUTONOMY_MAX_EXTERNAL_CALLS", "5")
    monkeypatch.setenv("TESS_AUTONOMY_MAX_RETRIES_PER_STEP", "1")
    get_settings.cache_clear()

    async def run():
        platform = await bootstrap_platform(connect_db=False)
        try:
            budget = platform.core_orchestrator.autonomy_budget
            assert budget.max_steps == 9
            assert budget.max_parallel_steps == 2
            assert budget.max_runtime_seconds == 75
            assert budget.max_external_calls == 5
            assert budget.max_retries_per_step == 1
        finally:
            await shutdown_platform(platform)

    try:
        asyncio.run(run())
    finally:
        get_settings.cache_clear()


def test_production_bootstrap_does_not_activate_legacy_agents():
    platform = asyncio.run(bootstrap_platform(connect_db=False))
    assert platform.agent_count() == 5
    assert {d.id for d in platform.agent_registry.list_definitions()} == {
        "support-agent", "city-agent", "market-agent", "bank-agent", "call-agent"
    }


def test_canonical_market_agent_has_its_declared_search_tool_registered():
    platform = asyncio.run(bootstrap_platform(connect_db=False))
    tool = platform.tess.tool_registry.get("search_product")
    binding = platform.tess.tool_registry.get_binding("search_product")

    assert tool is not None
    assert "market-agent" in tool.agent_ids
    assert tool.permissions == ["commerce:read"]
    assert binding is not None
    assert (binding.connector_id, binding.operation) == ("ecommerce", "search_products")
    assert platform.tess.summary()["agent_tool_coverage"]["market-agent"]["missing"] == []
    registered, params = platform.tool_registry._validate_call(
        "search_product",
        {"query": "sac"},
        agent_id="market-agent",
        permissions=["commerce:read"],
        confirmed=False,
    )
    assert registered.definition is tool
    assert params == {"query": "sac"}


def test_canonical_agent_capabilities_do_not_claim_unregistered_operations():
    platform = asyncio.run(bootstrap_platform(connect_db=False))
    definitions = {item.id: item for item in platform.agent_registry.list_definitions()}

    assert "suivre une commande" not in definitions["market-agent"].can
    assert "orders" not in definitions["market-agent"].scope
    assert "suivre une intervention" not in definitions["city-agent"].can
    assert not any("préparer une opération" in item for item in definitions["bank-agent"].can)


def test_bank_agent_declares_only_registered_tools_and_keeps_verification_in_core():
    platform = asyncio.run(bootstrap_platform(connect_db=False))
    bank = platform.agent_registry.get("bank-agent")

    assert bank is not None
    assert set(bank.definition.tools) == {"get_balance", "payment_status"}
    assert bank.definition.permissions == ["banking:read"]
    assert platform.tess.summary()["agent_tool_coverage"]["bank-agent"]["missing"] == []


def test_canonical_agent_permissions_match_their_registered_tools():
    platform = asyncio.run(bootstrap_platform(connect_db=False))

    for definition in platform.agent_registry.list_definitions():
        required = {
            permission
            for tool_id in definition.tools
            if (tool := platform.tool_registry.get(tool_id)) is not None
            for permission in tool.permissions
        }
        assert required <= set(definition.permissions), definition.id


def test_agent_contract_validation_rejects_missing_tool_and_permission():
    definition = AgentDefinition(
        id="test-agent", name="Test Agent", domain="test", description="test",
        permissions=["test:read"], tools=["test.lookup"], scope=["test"],
        can=["read"], cannot=[],
    )
    plugin = CanonicalAgent(_definition=definition)
    agent_registry = InMemoryAgentRegistry()
    agent_registry.register(plugin)
    tool_registry = InMemoryToolRegistry()

    with pytest.raises(ValueError, match="outil absent"):
        validate_registered_agent_contracts(agent_registry, tool_registry)

    tool_registry.register(
        ToolDefinition(
            tool_id="test.lookup", name="Lookup", agent_ids=["test-agent"],
            permissions=["test:admin"], input_schema={"type": "object"},
        )
    )
    with pytest.raises(ValueError, match="ne déclare pas les permissions"):
        validate_registered_agent_contracts(agent_registry, tool_registry)


def test_bootstrap_registers_support_tools_against_core_services():
    platform = asyncio.run(bootstrap_platform(connect_db=False))
    summary = platform.tess.summary()

    assert summary["agent_tool_coverage"]["support-agent"]["missing"] == []
    assert {
        "case.create", "case.get", "case.add_event", "follow_up.create", "search_knowledge",
    } <= {tool.definition.tool_id for tool in platform.tool_registry.list_local_tools()}


def test_call_agent_is_active_and_tool_requires_permission_and_confirmation():
    platform = asyncio.run(bootstrap_platform(connect_db=False))
    call_agent = platform.agent_registry.get("call-agent")
    tool = platform.tool_registry.get("make_call")
    binding = platform.tool_registry.get_binding("make_call")

    assert call_agent is not None
    assert call_agent.definition.permissions == ["communication:call"]
    assert call_agent.definition.tools == ["make_call"]
    assert platform.tess.summary()["agent_tool_coverage"]["call-agent"]["missing"] == []
    assert "call-agent" in platform.core_orchestrator.intent_engine.domain_agents[
        "communication"
    ]
    assert tool is not None
    assert tool.agent_ids == ["call-agent"]
    assert tool.permissions == ["communication:call"]
    assert tool.confirmation_required is True
    assert tool.input_schema["required"] == ["destination", "purpose"]
    assert binding is not None
    assert (binding.connector_id, binding.operation) == ("telecom", "initiate_call")

    with pytest.raises(PermissionError, match="Confirmation explicite requise"):
        platform.tool_registry._validate_call(
            "make_call",
            {"destination": "service local", "purpose": "signaler un danger"},
            agent_id="call-agent",
            permissions=["communication:call"],
            confirmed=False,
        )

    with pytest.raises(PermissionError, match="Permissions insuffisantes"):
        platform.tool_registry._validate_call(
            "make_call",
            {"destination": "service local", "purpose": "signaler un danger"},
            agent_id="call-agent",
            permissions=[],
            confirmed=True,
        )


def test_call_agent_collects_details_confirms_and_reports_mock_provider_unavailable(
    monkeypatch, tmp_path,
):
    from bootstrap import shutdown_platform

    async def run():
        platform = await bootstrap_platform(connect_db=False)
        try:
            connect = ConnectService(
                PlatformSettings(external_mode="MOCK", allow_mock_connectors=True)
            )
            connect.connect("call-user", "telecom", auth_token_ref="test-ref")
            monkeypatch.setattr(
                "core.registry.tool_registry.get_connect_service", lambda: connect
            )
            agent = CanonicalAgent(
                _definition=CALL_AGENT.definition,
                _tool_registry=platform.tool_registry,
                _event_bus=platform.event_bus,
            )
            case_service = CaseService(path=tmp_path / "confirmation-cases.json")
            platform.tool_registry.set_confirmation_consumer(
                case_service.consume_pending_action
            )

            missing = await agent.handle(
                AgentHandleInput(
                    intent="Appelle le service local",
                    mission_id="mission-call",
                    correlation_id="corr-call",
                    context={
                        "capability": "make_call",
                        "tool_arguments": {"destination": "service local"},
                        "user_id": "call-user",
                        "user_permissions": ["communication:call"],
                    },
                )
            )
            assert missing.status == "WAITING_USER"
            assert missing.output["missing_fields"] == ["purpose"]

            confirmation = await agent.handle(
                AgentHandleInput(
                    intent="Appelle le service local",
                    mission_id="mission-call",
                    correlation_id="corr-call",
                    context={
                        "capability": "make_call",
                        "tool_arguments": {
                            "destination": "service local",
                            "purpose": "transmettre le signalement de danger",
                        },
                        "user_id": "call-user",
                        "session_id": "session-call",
                        "user_permissions": ["communication:call"],
                    },
                )
            )
            assert confirmation.status == "WAITING_USER"
            assert confirmation.output["requires_confirmation"] is True
            assert confirmation.output["confirmation_preview"]["parameters"] == {
                "destination": "service local",
                "purpose": "transmettre le signalement de danger",
            }
            binding = confirmation.output["confirmation_binding"]
            pending_case = await case_service.create_or_update(
                user_id="call-user",
                session_id="session-call",
                values={
                    "status": CaseStatus.AWAITING_CONFIRMATION,
                    "collected": {"pending_action": binding},
                },
            )
            persisted_pending_case = pending_case.model_dump(mode="json")

            forged_confirmation = await agent.handle(
                AgentHandleInput(
                    intent="Appelle le service local",
                    mission_id="mission-call",
                    correlation_id="corr-call",
                    context={
                        "capability": "make_call",
                        "tool_arguments": {
                            "destination": "service local",
                            "purpose": "transmettre le signalement de danger",
                        },
                        "request_context": {"confirmed": True},
                        "user_id": "call-user",
                        "session_id": "session-call",
                        "user_permissions": ["communication:call"],
                    },
                )
            )
            assert forged_confirmation.status == "WAITING_USER"
            assert forged_confirmation.output["requires_confirmation"] is True

            changed_operation = await agent.handle(
                AgentHandleInput(
                    intent="Appelle le service local",
                    mission_id="mission-call",
                    correlation_id="corr-call",
                    context={
                        "capability": "make_call",
                        "tool_arguments": {
                            "destination": "autre numéro",
                            "purpose": "transmettre le signalement de danger",
                        },
                        "request_context": {
                            "confirmed": True,
                            "pending_case": persisted_pending_case,
                        },
                        "user_id": "call-user",
                        "session_id": "session-call",
                        "user_permissions": ["communication:call"],
                    },
                )
            )
            assert changed_operation.status == "WAITING_USER"
            assert changed_operation.output["requires_confirmation"] is True

            unavailable = await agent.handle(
                AgentHandleInput(
                    intent="Appelle le service local",
                    mission_id="mission-call",
                    correlation_id="corr-call",
                    context={
                        "capability": "make_call",
                        "tool_arguments": {
                            "destination": "service local",
                            "purpose": "transmettre le signalement de danger",
                        },
                        "request_context": {
                            "confirmed": True,
                            "pending_case": persisted_pending_case,
                        },
                        "user_id": "call-user",
                        "session_id": "session-call",
                        "user_permissions": ["communication:call"],
                    },
                )
            )
            assert unavailable.status == "REJECTED"
            assert unavailable.output["result"]["status"] == "UNAVAILABLE"
            assert unavailable.output["result"]["verified"] is False
            assert unavailable.output["result"]["data"]["status"] == "NOT_EXECUTED"

            replay = await agent.handle(
                AgentHandleInput(
                    intent="Appelle le service local",
                    mission_id="mission-call",
                    correlation_id="corr-call-replay",
                    context={
                        "capability": "make_call",
                        "tool_arguments": {
                            "destination": "service local",
                            "purpose": "transmettre le signalement de danger",
                        },
                        "request_context": {
                            "confirmed": True,
                            "pending_case": persisted_pending_case,
                        },
                        "user_id": "call-user",
                        "session_id": "session-call",
                        "user_permissions": ["communication:call"],
                    },
                )
            )
            assert replay.status == "WAITING_USER"
            assert replay.output["confirmation_claim_failed"] is True
            assert replay.output["outcome_unknown"] is True
        finally:
            await shutdown_platform(platform)

    asyncio.run(run())


def test_bootstrap_exposes_city_draft_and_confirmed_emergency_tool():
    from bootstrap import shutdown_platform

    async def build_and_check():
        platform = await bootstrap_platform(connect_db=False)
        try:
            summary = platform.tess.summary()
            definitions = {
                agent.id: agent for agent in platform.agent_registry.list_definitions()
            }
            draft = platform.tool_registry.get("city.report_draft")
            emergency = platform.tool_registry.get("send_emergency_alert")
            emergency_binding = platform.tool_registry.get_binding("send_emergency_alert")

            assert summary["agent_tool_coverage"]["city-agent"]["missing"] == []
            assert {"city.report_draft", "send_emergency_alert"} <= set(
                definitions["city-agent"].tools
            )
            assert draft is not None
            assert "city-agent" in draft.agent_ids
            assert draft.permissions == ["case:create", "incident:create"]
            assert any(
                item.definition.tool_id == "city.report_draft"
                for item in platform.tool_registry.list_local_tools()
            )

            assert emergency is not None
            assert emergency_binding is not None
            assert (emergency_binding.connector_id, emergency_binding.operation) == (
                "emergency", "report_incident"
            )
            assert emergency.permissions == ["emergency:report"]
            assert emergency.confirmation_required is True
            with pytest.raises(PermissionError, match="Confirmation explicite requise"):
                platform.tool_registry._validate_call(
                    "send_emergency_alert",
                    {"incident_type": "fire", "location": "Goma"},
                    agent_id="city-agent",
                    permissions=["emergency:report"],
                    confirmed=False,
                )
        finally:
            await shutdown_platform(platform)

    asyncio.run(build_and_check())


def test_bootstrap_shares_one_configured_llm_instance_across_runtime(monkeypatch):
    provider = HeuristicLLMProvider()
    factory_calls = []
    monkeypatch.setattr(
        "bootstrap.create_llm_provider",
        lambda: factory_calls.append(provider) or provider,
    )
    monkeypatch.setattr(
        "core.intelligence.config.get_ai_settings",
        lambda: SimpleNamespace(ai_enrich_plan=True, has_llm_credentials=lambda: True),
    )

    async def build_and_check():
        platform = await bootstrap_platform(connect_db=False)
        try:
            core = platform.tess.orchestrator
            assert core._intent_classifier._llm is provider
            assert core._llm_planner._llm is provider
            assert platform.orchestrator._llm_provider is provider
            assert platform.orchestrator._dialogue_llm._llm is provider
            assert len(factory_calls) == 1
        finally:
            await platform.followups.close()

    asyncio.run(build_and_check())


def test_bank_agent_never_claims_mock_balance_as_verified():
    async def run():
        platform = await bootstrap_platform(connect_db=False)
        connect = get_connect_service()
        connect.connect("bank-user-test", "banking", auth_token_ref="test-token-ref")
        bank = platform.agent_registry.get("bank-agent")
        assert bank is not None
        bank.bind_tool_registry(platform.tool_registry)
        try:
            return await bank.handle(
                AgentHandleInput(
                    intent="Quel est mon solde ?",
                    mission_id="m-test",
                    context={
                        "capability": "get_balance",
                        "tool_arguments": {},
                        "user_id": "bank-user-test",
                        "user_permissions": ["banking:read"],
                    },
                )
            )
        finally:
            await platform.followups.close()

    result = asyncio.run(run())

    assert result.output["executed"] is False
    assert result.output.get("provider_state") == "UNAVAILABLE", result.output
    assert result.output["result"]["status"] == "UNAVAILABLE"
    assert "amount_minor" not in result.output["result"]["data"]
    assert result.status == "REJECTED"


def test_canonical_agent_executes_only_its_registered_verified_tool():
    class Registry:
        def __init__(self):
            self.calls = []

        def get(self, tool_id):
            assert tool_id == "search_place"
            return ToolDefinition(
                tool_id=tool_id,
                name="Search place",
                agent_ids=["city-agent"],
                permissions=["geo:read"],
                input_schema={"type": "object", "required": ["query"]},
            )

        def execute(self, tool_id, user_id, arguments, **kwargs):
            self.calls.append((tool_id, user_id, arguments, kwargs))
            return {"status": "SUCCESS", "verified": True, "mode": "PRODUCTION", "data": {"places": []}}

    registry = Registry()
    agent = CanonicalAgent(
        _definition=AgentDefinition(
            id="city-agent", name="CityAgent", domain="city", description="city",
            permissions=["geo:read"], tools=["search_place"], scope=["city"],
            can=["search places"], cannot=[],
        ),
        _tool_registry=registry,
    )
    result = asyncio.run(agent.handle(AgentHandleInput(
        intent="Trouve Goma", mission_id="m-test",
        context={
            "capability": "search_place",
            "tool_arguments": {"query": "Goma"},
            "user_id": "u-test",
            "user_permissions": ["geo:read"],
        },
    )))

    assert result.status == "COMPLETED"
    assert result.output["executed"] is True
    assert registry.calls[0][2] == {"query": "Goma"}


@pytest.mark.asyncio
async def test_canonical_agent_emits_redacted_tool_lifecycle_events() -> None:
    bus = AsyncEventBus()
    events = []
    bus.subscribe("*", events.append)
    registry = InMemoryToolRegistry(event_bus=bus)

    async def handler(_user_id, _params, _context):
        return {
            "status": "SUCCESS",
            "verified": True,
            "mode": "PRODUCTION",
            "data": {"account_balance": "private"},
        }

    registry.register(
        ToolDefinition(
            tool_id="read_account",
            name="Read account",
            agent_ids=["bank-agent"],
            permissions=["banking:read"],
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        ),
        handler=handler,
    )
    agent = CanonicalAgent(
        _definition=AgentDefinition(
            id="bank-agent", name="BankAgent", domain="bank", description="bank",
            permissions=["banking:read"], tools=["read_account"], scope=["bank"],
            can=["read account"], cannot=[],
        ),
        _tool_registry=registry,
    )

    result = await agent.handle(
        AgentHandleInput(
            intent="Read my account",
            mission_id="mission-1",
            correlation_id="corr-1",
            context={
                "capability": "read_account",
                "tool_arguments": {},
                "user_id": "user-1",
                "user_permissions": ["banking:read"],
                "task_id": "task-1",
            },
        )
    )

    assert result.status == "COMPLETED"
    assert [event.event_type for event in events] == [
        EventType.TOOL_EXECUTION_STARTED.value,
        EventType.TOOL_EXECUTION_FINISHED.value,
    ]
    assert all(event.correlation_id == "corr-1" for event in events)
    assert events[0].payload["task_id"] == "task-1"
    assert events[1].payload["tool_status"] == "SUCCESS"
    assert events[1].payload["verified"] is True
    assert "data" not in events[1].payload
    assert "private" not in str(events[1].payload)


def test_canonical_agent_requests_missing_tool_arguments_without_executing():
    class Registry:
        called = False

        def get(self, tool_id):
            return ToolDefinition(
                tool_id=tool_id,
                name="Search place",
                agent_ids=["city-agent"],
                permissions=["geo:read"],
                input_schema={
                    "type": "object",
                    "required": ["query"],
                },
            )

        def execute(self, *args, **kwargs):
            self.called = True
            raise AssertionError("required arguments are missing")

    registry = Registry()
    agent = CanonicalAgent(
        _definition=AgentDefinition(
            id="city-agent", name="CityAgent", domain="city", description="city",
            permissions=["geo:read"], tools=["search_place"], scope=["city"],
            can=["search places"], cannot=[],
        ),
        _tool_registry=registry,
    )
    result = asyncio.run(agent.handle(AgentHandleInput(
        intent="Trouve ce lieu", mission_id="m-test",
        context={
            "capability": "search_place",
            "user_id": "u-test",
            "user_permissions": ["geo:read"],
        },
    )))

    assert result.status == "WAITING_USER"
    assert result.output["missing_fields"] == ["query"]
    assert registry.called is False


def test_canonical_agent_waits_for_explicit_tool_confirmation():
    class Registry:
        called = False

        def get(self, tool_id):
            return ToolDefinition(
                tool_id=tool_id,
                name="Create report",
                agent_ids=["city-agent"],
                permissions=["incident:create"],
                confirmation_required=True,
                input_schema={"type": "object"},
            )

        def execute(self, *args, **kwargs):
            self.called = True
            raise AssertionError("must wait for confirmation")

    registry = Registry()
    agent = CanonicalAgent(
        _definition=AgentDefinition(
            id="city-agent", name="CityAgent", domain="city", description="city",
            permissions=["incident:create"], tools=["report_incident"], scope=["city"],
            can=["report"], cannot=[],
        ),
        _tool_registry=registry,
    )
    result = asyncio.run(agent.handle(AgentHandleInput(
        intent="Signale l'incident", mission_id="m-test",
        context={
            "capability": "report_incident",
            "user_id": "u-test",
            "user_permissions": ["incident:create"],
        },
    )))

    assert result.status == "WAITING_USER"
    assert result.output["requires_confirmation"] is True
    assert registry.called is False


def test_local_tools_make_only_bound_agents_operational():
    platform = asyncio.run(bootstrap_platform(connect_db=False))
    catalog = build_capability_catalog(
        agent_registry=platform.agent_registry,
        tool_registry=platform.tool_registry,
        connect_service=platform.connect,
        user_id="user-1",
    )

    support = next(
        agent
        for agent in catalog["registered_agents"]
        if agent["name"] == "SupportAgent"
    )
    assert support["implementation_status"] == "IMPLEMENTED"
    assert support["available_for_real_execution"] is True
    assert support["status"] == "ONLINE"
    city = next(
        agent
        for agent in catalog["registered_agents"]
        if agent["name"] == "CityAgent"
    )
    assert city["available_for_real_execution"] is True
    city_tool = next(tool for tool in catalog["tools"] if tool["id"] == "search_place")
    assert city_tool["connector_mode"] == "LOCAL_CORE"
    assert city_tool["available_for_real_execution"] is True

    question_catalog = compact_capability_catalog(
        catalog,
        query="SupportAgent sert à quoi ici ?",
    )
    assert question_catalog["agents"][0]["name"] == "SupportAgent"
    assert question_catalog["registered_agents"][0]["name"] == "SupportAgent"
    answer = DialogueLLMAgent._grounded_capability_answer(
        text="SupportAgent sert à quoi ici ?",
        outcome={"capability_question": True, "information_need": "capability"},
        capabilities=question_catalog,
    )
    assert answer is not None
    assert "Assistance générale" in answer
    assert "agent enregistré" in answer.lower()

    inventory_catalog = compact_capability_catalog(
        catalog,
        query="Qu'est-ce que tu peux faire ?",
    )
    inventory_catalog["platform_capabilities"] = [
        {
            "id": "conversation",
            "name": "Conversation TESS",
            "description": "Répondre à l'utilisateur.",
            "available_for_real_execution": True,
        }
    ]
    inventory = DialogueLLMAgent._grounded_capability_answer(
        text="Qu'est-ce que tu peux faire ?",
        outcome={"capability_question": True, "information_need": "capability"},
        capabilities=inventory_catalog,
    )
    assert inventory is not None
    assert "SupportAgent" in inventory
    assert "CityAgent" in inventory
    assert "MarketAgent" not in inventory
