"""Handler WorkflowEngine → agents Python via AgentRegistry + ToolRegistry."""

from __future__ import annotations

import asyncio
from typing import Any, Callable

from agents.base.agent import AgentHandleInput
from agents.base.registry import InMemoryAgentRegistry
from agents.emergency.emergency_agent import EmergencyOrchestratorContext
from agents.emergency.workflows.fire_incident import run_fire_incident_workflow
from agents.emergency.workflows.medical_emergency import run_medical_emergency_workflow
from core.events.bus import AsyncEventBus
from core.config.settings import PlatformSettings
from core.registry.tool_registry import (
    InMemoryToolRegistry,
    resolve_workflow_tool_id,
)
from workflows.engine import WorkflowEngine

AgentHandler = Callable[[str, str, dict[str, Any]], dict[str, Any]]

EMERGENCY_WORKFLOW_IDS = frozenset({"fire_incident", "medical_emergency"})


def bootstrap_workflow_agents(
    registry: InMemoryAgentRegistry | None = None,
) -> InMemoryAgentRegistry:
    """Charge les agents Core/Urgence + domaines requis par les workflows YAML."""
    if registry is not None:
        return registry

    from agents.bootstrap import bootstrap_all_agents

    return bootstrap_all_agents().agent_registry


def _normalize_workflow_context(ctx: dict[str, Any]) -> dict[str, Any]:
    """Aligne le contexte WorkflowEngine sur les attentes des agents domaine."""
    normalized = dict(ctx)
    perms = normalized.get("permissions") or normalized.get("user_permissions") or []
    normalized.setdefault("permissions", perms)
    normalized.setdefault("user_permissions", perms)
    intent = normalized.get("intent")
    if isinstance(intent, str):
        normalized["intent"] = {"raw_text": intent}
    elif intent is None:
        normalized["intent"] = {"raw_text": normalized.get("text", "")}
    normalized.setdefault("text", normalized["intent"].get("raw_text", ""))
    return normalized


def _extract_params(action: str, ctx: dict[str, Any]) -> dict[str, Any]:
    """Construit les paramètres connecteur à partir du contexte workflow."""
    ctx = _normalize_workflow_context(ctx)
    intent = ctx.get("intent", {})
    steps = ctx.get("steps", {})
    params: dict[str, Any] = {}

    if action in ("get_traffic_status", "suggest_route"):
        location = steps.get("get_location", {}) or steps.get("locate", {})
        params["road_id"] = ctx.get("road_id", "main")
        if location:
            params["lat"] = location.get("lat")
            params["lon"] = location.get("lon")
    elif action == "geocode":
        params["query"] = ctx.get("destination") or ctx.get("query", "Goma centre")
    elif action == "check_balance":
        params["account_id"] = ctx.get("account_id", "default")
    elif action == "transfer_funds":
        params["amount"] = ctx.get("amount", 0)
        params["currency"] = ctx.get("currency", "USD")
    elif action == "control_device":
        params["device_id"] = ctx.get("device_id", "light_living")
        params["action"] = ctx.get("device_action", "on")
    elif action == "search_product":
        params["query"] = ctx.get("query") or intent.get("raw_text", "")
    elif action in ("send_sms", "make_call"):
        params["to"] = ctx.get("to", "")
        params["recipient"] = ctx.get("recipient", "")
        params["body"] = ctx.get("body", "")
    elif action == "push_notification":
        params["title"] = ctx.get("title", "TESS")
        params["body"] = ctx.get("body", ctx.get("text", ""))
    elif action == "report_abuse":
        params["description"] = ctx.get("description") or intent.get("raw_text", "")
    elif action == "legal_guidance":
        params["topic"] = ctx.get("topic") or intent.get("raw_text", "")
    elif action == "classify_incident":
        params["text"] = intent.get("raw_text", ctx.get("text", ""))
    elif action == "get_user_location":
        params["required_permissions"] = ["location:read"]
    elif action == "contact_fire_department":
        locate = steps.get("locate", {})
        params["location"] = locate.get("location") or locate.get("city") or ctx.get("location", "Goma")
    elif action == "triage":
        params["symptoms"] = ctx.get("symptoms", [])
    elif action == "find_hospital":
        locate = steps.get("locate", {})
        params["location"] = locate.get("location") or locate.get("city") or ctx.get("location", "Goma")
    elif action == "request_ambulance":
        triage = steps.get("triage", {})
        params["triage_severity"] = triage.get("severity", "HIGH")
    elif action == "log_action":
        params["logged_action"] = ctx.get("workflow_id", "workflow")

    return params


def _run_emergency_workflow_sync(
    workflow_id: str,
    registry: InMemoryAgentRegistry,
    event_bus: AsyncEventBus | None,
    ctx: dict[str, Any],
) -> dict[str, Any]:
    """Exécute fire_incident / medical_emergency via les runners Python d'urgence."""
    ctx = _normalize_workflow_context(ctx)
    intent = ctx.get("intent", {})
    orch_ctx = EmergencyOrchestratorContext(
        registry=registry,
        event_bus=event_bus,
        mission_id=str(ctx.get("mission_id", "wf_mission")),
        correlation_id=str(ctx.get("correlation_id", "corr_workflow")),
        intent=str(intent.get("raw_text", ctx.get("text", ""))),
        base_context={
            **ctx,
            "workflow": workflow_id,
            "user_permissions": ctx.get("user_permissions", []),
        },
    )

    async def _run() -> dict[str, Any]:
        if workflow_id == "fire_incident":
            return await run_fire_incident_workflow(orch_ctx)
        if workflow_id == "medical_emergency":
            return await run_medical_emergency_workflow(orch_ctx)
        raise ValueError(f"Workflow urgence inconnu: {workflow_id}")

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_run())
    finally:
        loop.close()


def create_registry_agent_handler(
    registry: InMemoryAgentRegistry,
    *,
    tool_registry: InMemoryToolRegistry | None = None,
    event_bus: AsyncEventBus | None = None,
    fallback: AgentHandler | None = None,
) -> AgentHandler:
    """
    Handler synchrone compatible WorkflowEngine.

    Priorité : ToolRegistry (Agent→Tool→Connector) → agent.handle() → stub.
    """
    stub_fallback = fallback or WorkflowEngine._default_agent_handler  # type: ignore[attr-defined]
    tools = tool_registry
    platform_settings = PlatformSettings()
    production_fail_closed = (
        str(platform_settings.external_mode).upper() == "PRODUCTION"
        and not platform_settings.allow_mock_connectors
    )

    def handler(agent_id: str, action: str, ctx: dict[str, Any]) -> dict[str, Any]:
        ctx = _normalize_workflow_context(ctx)
        tool_id = resolve_workflow_tool_id(action)

        if tools is not None:
            tool_def = tools.get(tool_id)
            binding = tools.get_binding(tool_id)
            if tool_def is not None and binding is not None:
                if agent_id not in tool_def.agent_ids:
                    raise PermissionError(
                        f"Agent non autorisé pour l'outil {tool_id}: {agent_id}"
                    )

                user_id = str(ctx.get("user_id", "system"))
                params = _extract_params(action, ctx)
                permissions = list(
                    ctx.get("user_permissions")
                    or ctx.get("permissions")
                    or []
                )
                result = tools.execute(
                    tool_id,
                    user_id,
                    params,
                    agent_id=agent_id,
                    permissions=permissions,
                    confirmed=bool(
                        ctx.get("confirmation_present", ctx.get("confirmed", False))
                    ),
                )
                return {
                    **result,
                    "agent": agent_id,
                    "action": action,
                    "tool_id": tool_id,
                    "mode": "connector",
                }

        plugin = registry.get(agent_id)
        if plugin is None:
            if production_fail_closed:
                return {
                    "agent": agent_id,
                    "action": action,
                    "status": "UNAVAILABLE",
                    "executed": False,
                    "verified": False,
                    "available_for_real_execution": False,
                    "error_code": "AGENT_IMPLEMENTATION_UNAVAILABLE",
                    "error": f"Aucune implémentation réelle enregistrée pour {agent_id}.",
                }
            return stub_fallback(agent_id, action, ctx)

        bind_tool_registry = getattr(plugin, "bind_tool_registry", None)
        if callable(bind_tool_registry) and tools is not None:
            bind_tool_registry(tools)

        handle_input = AgentHandleInput(
            intent=str(ctx.get("text") or ctx.get("intent", {}).get("raw_text", "")),
            context={
                **ctx,
                **(_extract_params(action, ctx)),
                "action": action,
                "tool_id": tool_id,
                "workflow": ctx.get("workflow_id"),
                "user_permissions": ctx.get("user_permissions", ctx.get("permissions", [])),
                "domain": ctx.get("intent", {}).get("classified_domain", "general"),
            },
            mission_id=str(ctx.get("mission_id", "")),
            correlation_id=str(ctx.get("correlation_id", "corr_default")),
        )

        loop = asyncio.new_event_loop()
        try:
            result = loop.run_until_complete(plugin.handle(handle_input))
        finally:
            loop.close()

        output: dict[str, Any] = dict(result.output or {})
        if production_fail_closed and (
            output.get("stub") is True
            or output.get("mock") is True
            or str(output.get("mode", "")).upper() in {"MOCK", "SIMULATED", "LOCAL_SIMULATION"}
        ):
            return {
                "agent": agent_id,
                "action": action,
                "status": "UNAVAILABLE",
                "executed": False,
                "verified": False,
                "available_for_real_execution": False,
                "error_code": "AGENT_STUB_DISABLED_IN_PRODUCTION",
                "error": f"L'agent {agent_id} ne possède pas d'exécution réelle disponible.",
            }
        if result.status == "REJECTED":
            raise RuntimeError(result.message or f"Agent {agent_id} a rejeté {action}")

        if action == "assess_risk" and "risk_level" in output and "level" not in output:
            output["level"] = output["risk_level"]

        output["agent"] = agent_id
        output["action"] = action
        output["mode"] = "registry"
        output["agent_status"] = result.status
        return output

    return handler


def create_emergency_workflow_handler(
    registry: InMemoryAgentRegistry,
    *,
    tool_registry: InMemoryToolRegistry | None = None,
    event_bus: AsyncEventBus | None = None,
) -> AgentHandler:
    """
    Handler WorkflowEngine avec délégation aux runners urgence (fire_incident, medical_emergency).

    Pour ces workflows, le premier appel agent déclenche le runner Python complet ;
    les appels suivants utilisent le handler registre standard (idempotent par step).
    """
    base_handler = create_registry_agent_handler(
        registry,
        tool_registry=tool_registry,
        event_bus=event_bus,
    )
    platform_settings = PlatformSettings()
    production_fail_closed = (
        str(platform_settings.external_mode).upper() == "PRODUCTION"
        and not platform_settings.allow_mock_connectors
    )
    _runner_cache: dict[str, dict[str, Any]] = {}

    def handler(agent_id: str, action: str, ctx: dict[str, Any]) -> dict[str, Any]:
        ctx = _normalize_workflow_context(ctx)
        workflow_id = str(ctx.get("workflow_id", ""))
        cache_key = f"{ctx.get('correlation_id', 'default')}:{workflow_id}"

        if workflow_id in EMERGENCY_WORKFLOW_IDS:
            if not bool(
                ctx.get("confirmation_present")
                or ctx.get("confirmed")
                or ctx.get("auto_confirm")
            ):
                return {
                    "agent": agent_id,
                    "action": action,
                    "status": "WAITING_APPROVAL",
                    "executed": False,
                    "verified": False,
                    "requires_confirmation": True,
                    "error": "Confirmation explicite requise avant tout traitement d'urgence.",
                }
            if production_fail_closed:
                return {
                    "agent": agent_id,
                    "action": action,
                    "status": "UNAVAILABLE",
                    "executed": False,
                    "verified": False,
                    "available_for_real_execution": False,
                    "error_code": "EMERGENCY_CONNECTOR_UNAVAILABLE",
                    "error": "Aucun connecteur d'urgence réel n'est configuré en production.",
                    "mode": "PRODUCTION",
                }
            steps = ctx.setdefault("steps", {})

            if cache_key not in _runner_cache:
                try:
                    run_result = _run_emergency_workflow_sync(
                        workflow_id,
                        registry,
                        event_bus,
                        ctx,
                    )
                    _runner_cache[cache_key] = run_result
                    for step in run_result.get("results", []):
                        step_action = step.get("action")
                        step_output = step.get("output") or {}
                        if step_action:
                            merged = {
                                **step_output,
                                "agent": step.get("agent_id", agent_id),
                                "action": step_action,
                                "mode": "emergency_workflow",
                                "step_id": step.get("step_id"),
                                "agent_status": step.get("status"),
                            }
                            steps[step.get("step_id", step_action)] = merged
                except Exception:
                    _runner_cache.pop(cache_key, None)
                    return base_handler(agent_id, action, ctx)

            run_result = _runner_cache.get(cache_key, {})
            for step in run_result.get("results", []):
                if step.get("agent_id") == agent_id and step.get("action") == action:
                    step_output = dict(step.get("output") or {})
                    return {
                        **step_output,
                        "agent": agent_id,
                        "action": action,
                        "mode": "emergency_workflow",
                        "step_id": step.get("step_id"),
                        "agent_status": step.get("status"),
                    }

        return base_handler(agent_id, action, ctx)

    return handler


def create_workflow_engine(
    registry: InMemoryAgentRegistry,
    *,
    tool_registry: InMemoryToolRegistry | None = None,
    event_bus: AsyncEventBus | None = None,
    use_emergency_runners: bool = True,
) -> WorkflowEngine:
    """Construit un WorkflowEngine branché sur le registre agents partagé."""
    handler_factory = (
        create_emergency_workflow_handler
        if use_emergency_runners
        else create_registry_agent_handler
    )
    return WorkflowEngine(
        agent_handler=handler_factory(
            registry,
            tool_registry=tool_registry,
            event_bus=event_bus,
        ),
    )
