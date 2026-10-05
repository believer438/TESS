"""Authoritative runtime facts exposed to the knowledge/context pipeline."""

from __future__ import annotations

from typing import Any

from core.intelligence.config import get_ai_settings


def _record(
    knowledge_id: str,
    content: str,
    *,
    value: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": f"runtime:{knowledge_id}",
        "content": content,
        "score": 1.0,
        "metadata": {
            "knowledge_id": knowledge_id,
            "knowledge_version": 1,
            "knowledge_status": "active",
            "knowledge_type": "current_state",
            "source": "runtime://tess",
            "source_type": "runtime_authoritative",
            "source_priority": 1,
            "verification_status": "verified",
            "confidence": 1.0,
            "value": value or {},
        },
    }


def build_runtime_knowledge(
    *,
    agent_registry: Any | None,
    tool_registry: Any | None,
    workflow_engine: Any | None,
) -> list[dict[str, Any]]:
    """Build current facts from loaded registries, never from old RAG text."""
    settings = get_ai_settings()
    provider = settings.effective_provider().value
    configured_model = (
        settings.openrouter_model
        if settings.ai_provider.value == "openrouter"
        else settings.ai_model
    )
    agents = agent_registry.list_definitions() if agent_registry is not None else []
    tools = tool_registry.list() if tool_registry is not None else []
    workflows = workflow_engine.list_workflows() if workflow_engine is not None else []
    agent_lines = [
        f"{definition.agent_id}: statut={getattr(definition.status, 'value', definition.status)}"
        for definition in sorted(agents, key=lambda item: item.agent_id)
    ]
    tool_lines = [
        f"{tool.tool_id}: agents={','.join(sorted(tool.agent_ids)) or 'aucun'}"
        for tool in sorted(tools, key=lambda item: item.tool_id)
    ]
    return [
        _record(
            "tess.runtime.ai_gateway",
            f"État runtime vérifié : provider effectif={provider}, modèle configuré={configured_model}, backend vectoriel={settings.vector_backend.value}.",
            value={
                "provider": provider,
                "model": configured_model,
                "vector_backend": settings.vector_backend.value,
            },
        ),
        _record(
            "tess.runtime.agents",
            f"Registre runtime vérifié : {len(agents)} agents chargés. " + " | ".join(agent_lines),
            value={"count": len(agents), "agents": agent_lines},
        ),
        _record(
            "tess.runtime.tools",
            f"Registre runtime vérifié : {len(tools)} outils enregistrés. " + " | ".join(tool_lines),
            value={"count": len(tools), "tools": tool_lines},
        ),
        _record(
            "tess.runtime.workflows",
            f"Registre runtime vérifié : {len(workflows)} workflows chargés.",
            value={"count": len(workflows)},
        ),
    ]


__all__ = ["build_runtime_knowledge"]
