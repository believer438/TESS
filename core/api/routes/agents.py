"""Routes de découverte et de santé des agents TESS."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from core.api.dependencies import UserDep
from core.api.services.mappers import (
    core_agent_definition_to_schema,
    domain_agent_to_schema,
)
from core.api.schemas import AgentDefinitionSchema

router = APIRouter()


def _all_agents(request: Request) -> list[tuple[Any, Any]]:
    tess = request.app.state.tess
    entries: list[tuple[Any, Any]] = []
    seen: set[str] = set()
    for registry, mapper in (
        (tess.core_agent_registry, core_agent_definition_to_schema),
        (tess.agent_registry, domain_agent_to_schema),
    ):
        for definition in registry.list_definitions():
            agent_id = getattr(definition, "agent_id", getattr(definition, "id", ""))
            if agent_id in seen:
                continue
            plugin = registry.get(agent_id)
            if plugin is not None:
                entries.append((plugin, mapper(definition)))
                seen.add(agent_id)
    return entries


@router.get("", response_model=list[AgentDefinitionSchema])
async def list_agents(request: Request, _user: UserDep) -> list[AgentDefinitionSchema]:
    return [schema for _, schema in _all_agents(request)]


@router.get("/health/summary")
async def agents_health_summary(request: Request, _user: UserDep) -> dict[str, Any]:
    entries = _all_agents(request)
    results = await asyncio.gather(
        *(plugin.health() for plugin, _ in entries),
        return_exceptions=True,
    )
    health: list[dict[str, Any]] = []
    for (plugin, schema), result in zip(entries, results):
        if isinstance(result, Exception):
            item = {"status": "OFFLINE", "details": str(result)}
        else:
            item = dict(result)
        health.append({"agent_id": schema.id, "name": schema.name, **item})

    online = sum(1 for item in health if item["status"] in {"healthy", "ONLINE"})
    return {
        "status": "ONLINE" if online == len(health) else "DEGRADED",
        "total": len(health),
        "core_agents_online": sum(
            1
            for plugin, _ in entries
            if plugin in [p for p in request.app.state.tess.core_agent_registry]
        ),
        "online": online,
        "agents_health": health,
    }


@router.get("/{agent_id}", response_model=AgentDefinitionSchema)
async def get_agent(agent_id: str, request: Request, _user: UserDep) -> AgentDefinitionSchema:
    for plugin, schema in _all_agents(request):
        if schema.id == agent_id:
            return schema
    raise HTTPException(status_code=404, detail="Agent introuvable")