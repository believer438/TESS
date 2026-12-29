"""Chargement allowlisté des plugins métier Python."""

from __future__ import annotations

import sys
from types import ModuleType

import pytest

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from agents.base.registry import InMemoryAgentRegistry
from agents.extensions import register_agent_extensions
from core.events.bus import AsyncEventBus
from core.registry.tool_registry import InMemoryToolRegistry
from core.types.common import ToolDefinition


class CatalogAgent(BaseAgent):
    def __init__(self, event_bus: AsyncEventBus) -> None:
        super().__init__(event_bus)
        self._definition = AgentDefinition(
            id="catalog-agent",
            name="Catalog Agent",
            domain="catalog",
            description="Recherche dans le catalogue métier.",
            permissions=["catalog:read"],
            tools=["catalog.lookup"],
            scope=["catalog"],
            can=["rechercher un élément du catalogue"],
            cannot=["modifier une commande"],
            keywords=["catalogue", "élément"],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        return AgentHandleResult(self.definition.id, "ACCEPTED", input.intent)


def _plugin_module(*, register_tool: bool = True, register_verifier: bool = False) -> ModuleType:
    module = ModuleType("tests_custom_catalog_plugin")

    def add_tools(registry: InMemoryToolRegistry) -> None:
        if register_tool:
            registry.register(
                ToolDefinition(
                    tool_id="catalog.lookup",
                    name="Lookup catalog",
                    agent_ids=["catalog-agent"],
                    permissions=["catalog:read"],
                    input_schema={"type": "object"},
                )
            )

    def create_agents(*, event_bus, tool_registry):
        return [CatalogAgent(event_bus)]

    module.register_tess_tools = add_tools
    module.create_tess_agents = create_agents
    if register_verifier:
        async def verify(_request):
            from core.tasks.reconciliation import TaskVerification, VerificationStatus
            return TaskVerification(status=VerificationStatus.UNAVAILABLE)

        def add_verifiers(reconciler):
            reconciler.register("catalog.lookup", verify)

        module.register_tess_task_verifiers = add_verifiers
    return module


def test_allowlisted_agent_plugin_registers_its_agent_and_authorized_tool(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "tests_custom_catalog_plugin", _plugin_module())
    agents = InMemoryAgentRegistry()
    tools = InMemoryToolRegistry()

    count = register_agent_extensions(
        ["tests_custom_catalog_plugin"],
        agent_registry=agents,
        tool_registry=tools,
        event_bus=AsyncEventBus(),
    )

    assert count == 1
    assert agents.get("catalog-agent") is not None
    assert tools.get("catalog.lookup").agent_ids == ["catalog-agent"]


def test_plugin_registration_rejects_an_empty_agent_collection(monkeypatch) -> None:
    module = _plugin_module()
    module.create_tess_agents = lambda **_kwargs: []
    monkeypatch.setitem(sys.modules, "tests_custom_catalog_plugin", module)

    with pytest.raises(ValueError, match="au moins un agent"):
        register_agent_extensions(
            ["tests_custom_catalog_plugin"],
            agent_registry=InMemoryAgentRegistry(),
            tool_registry=InMemoryToolRegistry(),
            event_bus=AsyncEventBus(),
        )


def test_plugin_registration_rejects_tools_owned_by_unknown_agents(monkeypatch) -> None:
    module = _plugin_module()
    register_catalog_tool = module.register_tess_tools

    def add_orphan_tool(registry: InMemoryToolRegistry) -> None:
        register_catalog_tool(registry)
        registry.register(
            ToolDefinition(
                tool_id="catalog.orphan",
                name="Orphan tool",
                agent_ids=["missing-agent"],
                permissions=["catalog:read"],
                input_schema={"type": "object"},
            )
        )

    module.register_tess_tools = add_orphan_tool
    monkeypatch.setitem(sys.modules, "tests_custom_catalog_plugin", module)

    with pytest.raises(ValueError, match="agents absents du registre"):
        register_agent_extensions(
            ["tests_custom_catalog_plugin"],
            agent_registry=InMemoryAgentRegistry(),
            tool_registry=InMemoryToolRegistry(),
            event_bus=AsyncEventBus(),
        )


def test_plugin_registration_fails_closed_when_declared_tool_is_missing(monkeypatch) -> None:
    monkeypatch.setitem(
        sys.modules,
        "tests_custom_catalog_plugin",
        _plugin_module(register_tool=False),
    )

    with pytest.raises(ValueError, match="outil absent"):
        register_agent_extensions(
            ["tests_custom_catalog_plugin"],
            agent_registry=InMemoryAgentRegistry(),
            tool_registry=InMemoryToolRegistry(),
            event_bus=AsyncEventBus(),
        )


def test_plugin_registration_rejects_a_tool_that_does_not_authorize_its_agent(monkeypatch) -> None:
    module = _plugin_module()

    def add_unowned_tool(registry: InMemoryToolRegistry) -> None:
        registry.register(
            ToolDefinition(
                tool_id="catalog.lookup",
                name="Lookup catalog",
                agent_ids=["another-agent"],
                permissions=["catalog:read"],
                input_schema={"type": "object"},
            )
        )

    module.register_tess_tools = add_unowned_tool
    monkeypatch.setitem(sys.modules, "tests_custom_catalog_plugin", module)

    with pytest.raises(ValueError, match="n'autorise pas"):
        register_agent_extensions(
            ["tests_custom_catalog_plugin"],
            agent_registry=InMemoryAgentRegistry(),
            tool_registry=InMemoryToolRegistry(),
            event_bus=AsyncEventBus(),
        )


def test_plugin_registration_rejects_undeclared_tool_permissions(monkeypatch) -> None:
    module = _plugin_module()

    def add_permission_mismatch(registry: InMemoryToolRegistry) -> None:
        registry.register(
            ToolDefinition(
                tool_id="catalog.lookup",
                name="Lookup catalog",
                agent_ids=["catalog-agent"],
                permissions=["catalog:admin"],
                input_schema={"type": "object"},
            )
        )

    module.register_tess_tools = add_permission_mismatch
    monkeypatch.setitem(sys.modules, "tests_custom_catalog_plugin", module)

    with pytest.raises(ValueError, match="ne déclare pas les permissions"):
        register_agent_extensions(
            ["tests_custom_catalog_plugin"],
            agent_registry=InMemoryAgentRegistry(),
            tool_registry=InMemoryToolRegistry(),
            event_bus=AsyncEventBus(),
        )


def test_plugin_registration_rejects_unsupported_tool_schema_constraints(monkeypatch) -> None:
    module = _plugin_module()

    def add_unsupported_schema(registry: InMemoryToolRegistry) -> None:
        registry.register(
            ToolDefinition(
                tool_id="catalog.lookup",
                name="Lookup catalog",
                agent_ids=["catalog-agent"],
                permissions=["catalog:read"],
                input_schema={
                    "type": "object",
                    "properties": {"code": {"type": "string", "pattern": "^[A-Z]+$"}},
                },
            )
        )

    module.register_tess_tools = add_unsupported_schema
    monkeypatch.setitem(sys.modules, "tests_custom_catalog_plugin", module)

    with pytest.raises(ValueError, match="mots-clés non pris en charge: pattern"):
        register_agent_extensions(
            ["tests_custom_catalog_plugin"],
            agent_registry=InMemoryAgentRegistry(),
            tool_registry=InMemoryToolRegistry(),
            event_bus=AsyncEventBus(),
        )


def test_plugin_registration_rejects_malformed_schema_type_without_crashing(monkeypatch) -> None:
    module = _plugin_module()

    def add_malformed_schema(registry: InMemoryToolRegistry) -> None:
        registry.register(
            ToolDefinition(
                tool_id="catalog.lookup",
                name="Lookup catalog",
                agent_ids=["catalog-agent"],
                permissions=["catalog:read"],
                input_schema={"type": ["string", "null"]},
            )
        )

    module.register_tess_tools = add_malformed_schema
    monkeypatch.setitem(sys.modules, "tests_custom_catalog_plugin", module)

    with pytest.raises(ValueError, match="type JSON non pris en charge"):
        register_agent_extensions(
            ["tests_custom_catalog_plugin"],
            agent_registry=InMemoryAgentRegistry(),
            tool_registry=InMemoryToolRegistry(),
            event_bus=AsyncEventBus(),
        )


@pytest.mark.parametrize("module_name", ["", ".secret", "a..b", "a/path", "a-b"])
def test_plugin_module_allowlist_requires_python_module_names(module_name: str) -> None:
    with pytest.raises(ValueError, match="Nom de module agent invalide"):
        register_agent_extensions(
            [module_name],
            agent_registry=InMemoryAgentRegistry(),
            tool_registry=InMemoryToolRegistry(),
            event_bus=AsyncEventBus(),
        )


def test_default_agent_module_setting_is_empty() -> None:
    from core.config.settings import PlatformSettings

    assert PlatformSettings().agent_plugin_modules == []


def test_agent_module_allowlist_reads_json_from_platform_environment(monkeypatch) -> None:
    from core.config.settings import PlatformSettings

    monkeypatch.setenv("TESS_AGENT_PLUGIN_MODULES", '["tess_custom_agents.catalog"]')

    settings = PlatformSettings(_env_file=None)

    assert settings.agent_plugin_modules == ["tess_custom_agents.catalog"]


def test_autonomy_budget_reads_bounded_server_configuration(monkeypatch) -> None:
    from core.config.settings import PlatformSettings

    monkeypatch.setenv("TESS_AUTONOMY_MAX_STEPS", "18")
    monkeypatch.setenv("TESS_AUTONOMY_MAX_PARALLEL_STEPS", "3")
    monkeypatch.setenv("TESS_AUTONOMY_MAX_RUNTIME_SECONDS", "90")
    monkeypatch.setenv("TESS_AUTONOMY_MAX_EXTERNAL_CALLS", "6")
    monkeypatch.setenv("TESS_AUTONOMY_MAX_RETRIES_PER_STEP", "1")

    settings = PlatformSettings(_env_file=None)

    assert settings.autonomy_max_steps == 18
    assert settings.autonomy_max_parallel_steps == 3
    assert settings.autonomy_max_runtime_seconds == 90
    assert settings.autonomy_max_external_calls == 6
    assert settings.autonomy_max_retries_per_step == 1


def test_production_bootstrap_loads_configured_agent_modules(monkeypatch) -> None:
    from types import SimpleNamespace

    import agents.tess_bootstrap as tess_bootstrap

    monkeypatch.setitem(sys.modules, "tests_custom_catalog_plugin", _plugin_module(register_verifier=True))
    monkeypatch.setattr(
        tess_bootstrap,
        "get_settings",
        lambda: SimpleNamespace(
            platform=SimpleNamespace(agent_plugin_modules=["tests_custom_catalog_plugin"])
        ),
    )

    platform = tess_bootstrap.bootstrap_tess()

    assert platform.agent_registry.get("catalog-agent") is not None
    assert platform.core_agent_registry.get("catalog-agent") is not None
    assert platform.tool_registry.get("catalog.lookup") is not None
    assert platform.orchestrator.task_reconciler.registered_capabilities == ("catalog.lookup",)
    summary = platform.summary()
    assert "catalog-agent" in summary["agent_ids"]
    assert summary["task_verifiers"] == ["catalog.lookup"]
