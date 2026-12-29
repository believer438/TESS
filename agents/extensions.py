"""Chargement explicite de plugins d'agents métier de confiance."""

from __future__ import annotations

from collections.abc import Iterable
from importlib import import_module
from types import ModuleType

from agents.base.agent import AgentDefinition, AgentPlugin
from agents.base.registry import InMemoryAgentRegistry
from core.events.bus import AsyncEventBus
from core.registry.tool_registry import InMemoryToolRegistry
from core.tasks.reconciliation import TaskReconciler


def _module_name(value: str) -> str:
    name = value.strip()
    if not name or any(not part.isidentifier() for part in name.split(".")):
        raise ValueError(f"Nom de module agent invalide: {value!r}")
    return name


def _load_module(name: str) -> ModuleType:
    try:
        return import_module(name)
    except Exception as exc:
        raise RuntimeError(f"Impossible de charger le plugin agent {name!r}.") from exc


def _validate_plugin(plugin: object, tool_registry: InMemoryToolRegistry) -> AgentPlugin:
    definition = getattr(plugin, "definition", None)
    if not isinstance(definition, AgentDefinition):
        raise TypeError("Chaque plugin doit exposer une AgentDefinition valide.")
    if not definition.id.strip() or definition.status != "ENABLED":
        raise ValueError(f"L'agent {definition.id!r} doit avoir un ID et être ENABLED.")
    if not callable(getattr(plugin, "handle", None)) or not callable(
        getattr(plugin, "health", None)
    ):
        raise TypeError(f"L'agent {definition.id!r} ne respecte pas le contrat AgentPlugin.")

    for tool_id in definition.tools:
        tool = tool_registry.get(tool_id)
        if tool is None:
            raise ValueError(
                f"L'agent {definition.id!r} déclare l'outil absent {tool_id!r}."
            )
        if definition.id not in tool.agent_ids:
            raise ValueError(
                f"L'outil {tool_id!r} n'autorise pas l'agent {definition.id!r}."
            )
        undeclared_permissions = set(tool.permissions) - set(definition.permissions)
        if undeclared_permissions:
            missing = ", ".join(sorted(undeclared_permissions))
            raise ValueError(
                f"L'agent {definition.id!r} ne déclare pas les permissions de "
                f"{tool_id!r}: {missing}."
            )
    return plugin  # type: ignore[return-value]


def validate_registered_agent_contracts(
    agent_registry: InMemoryAgentRegistry,
    tool_registry: InMemoryToolRegistry,
) -> None:
    """Fail startup if any active agent/tool/permission contract is incomplete."""
    definitions = agent_registry.list_definitions()
    active_ids = {definition.id for definition in definitions}
    _validate_tool_owners(tool_registry, active_ids)
    for definition in definitions:
        plugin = agent_registry.get(definition.id)
        if plugin is None:
            raise ValueError(f"L'agent {definition.id!r} est absent de son registre.")
        _validate_plugin(plugin, tool_registry)


def _validate_tool_owners(
    tool_registry: InMemoryToolRegistry,
    active_agent_ids: set[str],
) -> None:
    """Reject tools that can be called directly but belong to no active agent."""
    for tool in tool_registry.list():
        if not tool.agent_ids:
            raise ValueError(f"L'outil {tool.tool_id!r} doit déclarer au moins un agent.")
        unknown_agents = set(tool.agent_ids) - active_agent_ids
        if unknown_agents:
            unknown = ", ".join(sorted(unknown_agents))
            raise ValueError(
                f"L'outil {tool.tool_id!r} référence des agents absents du registre: {unknown}."
            )


def register_agent_extensions(
    module_names: Iterable[str],
    *,
    agent_registry: InMemoryAgentRegistry,
    tool_registry: InMemoryToolRegistry,
    event_bus: AsyncEventBus,
) -> int:
    """Charge les modules listés par l'opérateur et enregistre leurs agents.

    Un module peut exposer ``register_tess_tools(tool_registry)`` puis doit
    exposer ``create_tess_agents(event_bus=..., tool_registry=...)``. Les noms
    de modules sont une allowlist de code Python de confiance, jamais une entrée
    venant d'une requête utilisateur.
    """
    names = [_module_name(name) for name in module_names]
    if len(names) != len(set(names)):
        raise ValueError("Un module plugin TESS ne peut être configuré qu'une fois.")

    existing_ids = {definition.id for definition in agent_registry.list_definitions()}
    pending: list[AgentPlugin] = []
    pending_ids: set[str] = set()

    for name in names:
        module = _load_module(name)
        register_tools = getattr(module, "register_tess_tools", None)
        if register_tools is not None:
            if not callable(register_tools):
                raise TypeError(f"{name!r}: register_tess_tools doit être appelable.")
            register_tools(tool_registry)

        factory = getattr(module, "create_tess_agents", None)
        if not callable(factory):
            raise TypeError(f"{name!r}: create_tess_agents(event_bus, tool_registry) requis.")
        plugins = factory(event_bus=event_bus, tool_registry=tool_registry)
        if not isinstance(plugins, Iterable) or isinstance(plugins, (str, bytes, dict)):
            raise TypeError(f"{name!r}: create_tess_agents doit retourner une collection d'agents.")
        plugins = list(plugins)
        if not plugins:
            raise ValueError(f"{name!r}: create_tess_agents doit retourner au moins un agent.")

        for candidate in plugins:
            plugin = _validate_plugin(candidate, tool_registry)
            agent_id = plugin.definition.id
            if agent_id in existing_ids or agent_id in pending_ids:
                raise ValueError(f"ID d'agent déjà enregistré: {agent_id!r}.")
            pending.append(plugin)
            pending_ids.add(agent_id)

    _validate_tool_owners(tool_registry, existing_ids | pending_ids)
    for plugin in pending:
        agent_registry.register(plugin)
    return len(pending)


def register_task_verifier_extensions(
    module_names: Iterable[str],
    *,
    task_reconciler: TaskReconciler,
) -> int:
    """Charge les vérificateurs optionnels des mêmes plugins métier.

    Un plugin peut exposer ``register_tess_task_verifiers(task_reconciler)``.
    Ses vérificateurs consultent leur source métier et sont réveillés par
    ``TASK_EXTERNAL_RESULT_AVAILABLE``. Leur code reste dans les plugins
    explicitement configurés côté serveur.
    """
    names = [_module_name(name) for name in module_names]
    if len(names) != len(set(names)):
        raise ValueError("Un module plugin TESS ne peut être configuré qu'une fois.")
    registered = 0
    for name in names:
        module = _load_module(name)
        register = getattr(module, "register_tess_task_verifiers", None)
        if register is None:
            continue
        if not callable(register):
            raise TypeError(f"{name!r}: register_tess_task_verifiers doit être appelable.")
        register(task_reconciler)
        registered += 1
    return registered


__all__ = [
    "register_agent_extensions",
    "register_task_verifier_extensions",
    "validate_registered_agent_contracts",
]
