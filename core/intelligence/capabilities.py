"""Catalogue runtime des capacités réellement exposées au LLM.

Le catalogue est une vue de lecture : il ne donne jamais au modèle un accès
direct à un connecteur. Il sert à éviter qu'une réponse annonce une capacité,
une permission ou un service qui n'existe pas dans le runtime courant.
"""

from __future__ import annotations

from collections.abc import Iterator
from copy import deepcopy
import json
import re
from typing import Any


def _is_runtime_state(value: Any, expected: str) -> bool:
    """Compare enum/string states without treating DISCONNECTED as CONNECTED."""
    normalized = str(value or "").strip().upper().split(".")[-1]
    return normalized == expected.upper()


def _relevance_score(item: dict[str, Any], query: str, domain: str) -> int:
    """Rank registry entries without turning routing into a keyword trigger.

    This is only context reduction: the LLM still decides the intent and the
    orchestrator validates the selected capability.  The score combines all
    registry metadata instead of dispatching on a hard-coded word list.
    """
    if not query.strip():
        return 0
    searchable = " ".join(
        str(item.get(key, ""))
        for key in (
            "id", "name", "description", "domains", "capabilities", "keywords", "tools"
        )
    ).casefold()
    tokens = {
        token for token in re.findall(r"[\wÀ-ÿ]+", query.casefold())
        if len(token) > 3
    }
    entry_tokens = {
        token for token in re.findall(r"[\wÀ-ÿ]+", searchable)
        if len(token) > 3
    }
    score = len(tokens & entry_tokens)
    normalized_query = re.sub(r"[^a-z0-9]", "", query.casefold())
    normalized_names = (
        re.sub(r"[^a-z0-9]", "", str(item.get(key, "")).casefold())
        for key in ("id", "name")
    )
    if any(name and name in normalized_query for name in normalized_names):
        score += 10
    if domain and domain not in {"general", ""} and domain.casefold() in searchable:
        score += 3
    if item.get("available_for_real_execution") is True:
        score += 1
    return score


def compact_capability_catalog(
    catalog: dict[str, Any],
    *,
    domain: str = "general",
    query: str = "",
    max_agents: int = 6,
    max_tools: int = 10,
) -> dict[str, Any]:
    """Réduit le contexte LLM sans modifier les capacités réelles du runtime."""
    domain = (domain or "general").lower()
    # Une description d'agent ou un stub de Phase 0 n'est pas une capacité
    # utilisable. Le catalogue public destiné au LLM ne doit exposer que les
    # capacités dont le runtime confirme l'exécution réelle.
    agents = [
        item for item in list(catalog.get("agents", []))
        if isinstance(item, dict) and item.get("available_for_real_execution") is True
    ]
    tools = [
        item for item in list(catalog.get("tools", []))
        if isinstance(item, dict) and item.get("available_for_real_execution") is True
    ]
    # A catalogue may already have passed through this compactor (the API
    # prepares it before handing it to the classifier). Preserve its filtered
    # routing candidates instead of falling back to every executable agent on
    # the second pass.
    registry_agents = catalog.get("routing_agents")
    if not isinstance(registry_agents, list):
        registry_agents = catalog.get("registered_agents")
    if not isinstance(registry_agents, list):
        registry_agents = catalog.get("agents", [])
    routing_agents = [
        item for item in registry_agents
        if isinstance(item, dict) and item.get("id")
    ]
    if query.strip():
        ranked_agents = [
            (item, _relevance_score(item, query, domain))
            for item in routing_agents
        ]
        ranked_agents.sort(key=lambda ranked: ranked[1], reverse=True)
        best_score = ranked_agents[0][1] if ranked_agents else 0
        routing_agents = [
            item
            for item, score in ranked_agents
            if best_score > 0 and score == best_score
        ]
    routing_agents = routing_agents[:max_agents]
    if query.strip():
        agents.sort(key=lambda item: _relevance_score(item, query, domain), reverse=True)
    if domain not in {"general", ""}:
        selected = [
            item for item in agents
            if domain in {str(value).lower() for value in item.get("domains", [])}
            or domain in str(item.get("id", "")).lower()
            or domain in str(item.get("description", "")).lower()
        ]
        agents = selected
    if query.strip():
        agents.sort(key=lambda item: _relevance_score(item, query, domain), reverse=True)
    agents = agents[:max_agents]
    agent_ids = {str(item.get("id")) for item in agents}
    if domain not in {"general", ""}:
        selected_tools = [
            item for item in tools
            if agent_ids.intersection(str(value) for value in item.get("agents", []))
            or domain in str(item.get("id", "")).lower()
            or domain in str(item.get("description", "")).lower()
        ]
        tools = selected_tools
    if query.strip():
        tools.sort(key=lambda item: _relevance_score(item, query, domain), reverse=True)
    return {
        "platform_capabilities": [
            {
                key: item.get(key)
                for key in (
                    "id", "name", "description", "status",
                    "available_for_real_execution",
                )
                if item.get(key) not in (None, "", [])
            }
            for item in list(catalog.get("platform_capabilities", []))[:12]
            if isinstance(item, dict) and item.get("available_for_real_execution") is True
        ],
        "agents": [
            {key: item.get(key) for key in ("id", "name", "description", "domains", "capabilities", "tools", "permissions", "risk_level", "status", "available_for_real_execution") if key in item}
            for item in agents
        ],
        # The router needs to know which registered agent owns a domain even
        # when that agent has no executable production tool. This list is for
        # responsibility routing only; execution continues to use `agents`
        # and `tools`, which contain available runtime capabilities only.
        "routing_agents": [
            {
                key: item.get(key)
                for key in (
                    "id", "name", "description", "domains", "capabilities", "keywords",
                    "status", "implementation_status", "available_for_real_execution",
                )
                if key in item
            }
            for item in routing_agents
        ],
        "tools": [
            {key: item.get(key) for key in ("id", "name", "description", "agents", "permissions", "risk_level", "confirmation_required", "connector_status", "connector_mode", "available_for_real_execution") if key in item}
            for item in tools[:max_tools]
        ],
        "services": [
            {key: item.get(key) for key in ("service_id", "connector_id", "status", "mode", "available_for_real_execution") if key in item}
            for item in list(catalog.get("services", []))[:8]
            if isinstance(item, dict) and item.get("available_for_real_execution") is True
        ],
        "workflows": [str(item) for item in list(catalog.get("workflows", []))[:24]],
        "rules": catalog.get("rules", {}),
        **(
            {
                "registered_agents": [
                    {
                        key: item.get(key)
                        for key in (
                            "id", "name", "description", "domains", "capabilities",
                            "status", "implementation_status",
                            "available_for_real_execution",
                        )
                        if key in item
                    }
                    for item in (
                        catalog.get("registered_agents")
                        if isinstance(catalog.get("registered_agents"), list)
                        else []
                    )
                    if isinstance(item, dict)
                    and _matches_explicit_capability_reference(item, query)
                ][:3]
            }
            if query.strip()
            and any(
                _matches_explicit_capability_reference(item, query)
                for item in (
                    catalog.get("registered_agents")
                    if isinstance(catalog.get("registered_agents"), list)
                    else []
                )
                if isinstance(item, dict)
            )
            else {}
        ),
    }


def bound_capability_catalog(catalog: dict[str, Any], *, max_chars: int = 6000) -> dict[str, Any]:
    """Fit a compact capability catalogue without cutting through its JSON contract."""
    if max_chars < 20:
        raise ValueError("max_chars doit être au moins égal à 20.")
    bounded = deepcopy(catalog)
    list_sections = (
        "workflows", "services", "registered_agents", "platform_capabilities",
        "tools", "agents", "routing_agents",
    )

    def serialized() -> str:
        return json.dumps(bounded, ensure_ascii=False, separators=(",", ":"))

    while len(serialized()) > max_chars:
        bounded["context_truncated"] = True
        # Entries are relevance-sorted by compact_capability_catalog, so remove
        # each section's tail first and retain its best matching capabilities.
        candidates = [
            (len(json.dumps(value, ensure_ascii=False)), section)
            for section in list_sections
            if isinstance(bounded.get(section), list) and len(bounded[section]) > 1
            for value in [bounded[section][-1]]
        ]
        if candidates:
            _, section = max(candidates)
            bounded[section].pop()
            continue

        strings = [
            (len(value), path)
            for path, value in _catalog_strings(bounded)
            if len(value) > 128
        ]
        if strings:
            length, path = max(strings)
            value = _catalog_value_at(bounded, path)
            _set_catalog_value(bounded, path, value[: max(96, length // 2)] + "…")
            continue

        optional_sections = [
            section for section in (*list_sections, "rules") if section in bounded
        ]
        if not optional_sections:
            return {"context_truncated": True}
        del bounded[optional_sections[0]]

    return bounded


def _catalog_strings(
    value: Any, path: tuple[str | int, ...] = ()
) -> Iterator[tuple[tuple[str | int, ...], str]]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _catalog_strings(item, (*path, key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _catalog_strings(item, (*path, index))
    elif isinstance(value, str):
        yield path, value


def _catalog_value_at(value: Any, path: tuple[str | int, ...]) -> str:
    for key in path:
        value = value[key]
    return value


def _set_catalog_value(value: Any, path: tuple[str | int, ...], replacement: str) -> None:
    for key in path[:-1]:
        value = value[key]
    value[path[-1]] = replacement


def _matches_explicit_capability_reference(item: dict[str, Any], query: str) -> bool:
    """Expose a non-operational definition only when the user names it."""
    normalized_query = re.sub(r"[^a-z0-9]", "", query.casefold())
    generic_terms = {"agent", "service", "tool", "outil", "services", "outils"}
    item_tokens = {
        token
        for token in re.findall(
            r"[\wÀ-ÿ]+",
            " ".join(str(item.get(key, "")) for key in ("id", "name")),
        )
        if token.casefold() not in generic_terms and len(token) > 3
    }
    exact_name = any(
        normalized_name
        and normalized_name in normalized_query
        for normalized_name in (
            re.sub(r"[^a-z0-9]", "", str(item.get(key, "")).casefold())
            for key in ("id", "name")
        )
    )
    query_tokens = {
        token.casefold()
        for token in re.findall(r"[\wÀ-ÿ]+", query)
        if token.casefold() not in generic_terms and len(token) > 3
    }
    return exact_name or bool(item_tokens.intersection(query_tokens))


def resolve_capability_request(
    catalog: dict[str, Any],
    request: dict[str, Any] | None,
    *,
    limit: int = 4,
) -> dict[str, Any]:
    """Valide une référence de capacité sans interpréter le langage humain.

    Une demande abstraite reste abstraite : le backend ne la transforme plus
    en agent ou outil par recouvrement de mots. Si le modèle fournit un
    identifiant explicite, il est vérifié contre le catalogue. Sinon, le
    résultat demande au passage LLM de sélectionner à partir de la vue
    bornée déjà fournie.
    """
    if not isinstance(request, dict):
        return {"status": "not_requested", "matches": []}
    explicit_ids = {
        str(request.get(key, "")).strip()
        for key in ("id", "capability_id", "agent_id", "tool_id", "workflow_id")
        if str(request.get(key, "")).strip()
    }
    matches: list[dict[str, Any]] = []
    for section in ("agents", "tools", "workflows"):
        items = catalog.get(section, [])
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("id", "")).strip()
            if not explicit_ids or item_id not in explicit_ids:
                continue
            matches.append({
                "section": section,
                "id": item_id,
                "name": item.get("name"),
                "description": item.get("description"),
                "status": item.get("status"),
                "available_for_real_execution": item.get("available_for_real_execution"),
            })
    public_matches = matches[: max(1, limit)]
    return {
        "status": (
            "resolved" if public_matches
            else "needs_model_selection"
        ),
        "matches": public_matches,
        "request": {
            key: request.get(key)
            for key in ("capability", "goal", "reason", "operation")
            if request.get(key) not in (None, "")
        },
    }


def build_capability_catalog(
    *,
    agent_registry: Any | None = None,
    tool_registry: Any | None = None,
    connect_service: Any | None = None,
    user_id: str | None = None,
    platform_capabilities: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Construit un catalogue JSON-safe et sans secrets pour une requête."""
    agents: list[dict[str, Any]] = []
    registered_agents: list[dict[str, Any]] = []
    if agent_registry is not None:
        definitions = getattr(agent_registry, "list_definitions", lambda: [])()
        for definition in definitions:
            agent_id = getattr(definition, "agent_id", getattr(definition, "id", ""))
            plugin = getattr(agent_registry, "get", lambda _id: None)(agent_id)
            implementation_name = type(plugin).__name__.casefold() if plugin is not None else ""
            metadata = getattr(definition, "metadata", {}) or {}
            explicitly_implemented = getattr(plugin, "implemented", None)
            if explicitly_implemented is None:
                explicitly_implemented = getattr(
                    getattr(plugin, "_agent", None),
                    "implemented",
                    metadata.get("implemented"),
                )
            declared_status = str(
                getattr(definition, "status", "ONLINE")
            ).upper().split(".")[-1]
            is_stub = (
                plugin is not None
                and (
                    "stub" in implementation_name
                    or metadata.get("stub") is True
                    or metadata.get("implemented") is False
                    or explicitly_implemented is False
                )
            )
            is_available = plugin is not None and not is_stub and declared_status in {
                "ONLINE", "ENABLED", "DEGRADED", "HEALTHY",
            }
            agent_entry = {
                "id": agent_id,
                "name": getattr(definition, "name", ""),
                "description": getattr(definition, "description", ""),
                "domains": list(getattr(definition, "supported_domains", []) or getattr(definition, "scope", [])),
                "capabilities": list(getattr(definition, "capabilities", []) or getattr(definition, "can", [])),
                "keywords": list(getattr(definition, "keywords", []) or []),
                "tools": list(getattr(definition, "tools", [])),
                "permissions": list(getattr(definition, "permissions", [])),
                "risk_level": str(getattr(definition, "risk_level", "LOW")),
                "status": "ONLINE" if is_available else "UNAVAILABLE",
                "implementation_status": (
                    "UNAVAILABLE" if plugin is None
                    else "STUB" if is_stub
                    else "IMPLEMENTED"
                ),
                "available_for_real_execution": is_available,
            }
            registered_agents.append(agent_entry)
            if is_available:
                agents.append(agent_entry)

    tools: list[dict[str, Any]] = []
    if tool_registry is not None:
        local_tool_ids = {
            str(item.definition.tool_id)
            for item in getattr(tool_registry, "list_local_tools", lambda: [])()
        }
        for tool in getattr(tool_registry, "list", lambda: [])():
            binding = getattr(tool_registry, "get_binding", lambda _id: None)(tool.tool_id)
            service = None
            if binding is not None and connect_service is not None:
                service = getattr(connect_service, "get_service", lambda *_args: None)(
                    user_id or "", binding.connector_id
                )
            connector_mode = str(getattr(service, "mode", "UNCONFIGURED"))
            connector_status = str(getattr(service, "status", "UNAVAILABLE"))
            is_local = binding is None and tool.tool_id in local_tool_ids
            real_execution = is_local or (
                _is_runtime_state(connector_status, "CONNECTED")
                and _is_runtime_state(connector_mode, "PRODUCTION")
            )
            if is_local:
                connector_mode = "LOCAL_CORE"
                connector_status = "AVAILABLE"
            tools.append(
                {
                    "id": tool.tool_id,
                    "name": tool.name,
                    "description": tool.description,
                    "agents": list(tool.agent_ids),
                    "permissions": list(tool.permissions),
                    "risk_level": str(tool.risk_level),
                    "confirmation_required": bool(tool.confirmation_required),
                    "input_schema": tool.input_schema,
                    "output_schema": tool.output_schema,
                    "binding": ({"connector": binding.connector_id, "operation": binding.operation} if binding is not None else None),
                    "connector_status": connector_status,
                    "connector_mode": connector_mode,
                    "available_for_real_execution": real_execution,
                }
            )

    # Un agent dont le code sait appeler le registre n'est pas forcément
    # connecté à un service réel. N'exposer sa capacité opérationnelle que
    # lorsqu'au moins un de ses outils déclarés est lié à un connecteur actif.
    for agent in registered_agents:
        agent_id = str(agent.get("id", ""))
        real_tool_ids = {
            str(tool.get("id"))
            for tool in tools
            if tool.get("available_for_real_execution") is True
            and agent_id in tool.get("agents", [])
        }
        has_real_tool = bool(set(agent.get("tools", [])) & real_tool_ids)
        agent["available_for_real_execution"] = (
            agent.get("implementation_status") == "IMPLEMENTED"
            and has_real_tool
        )
        agent["status"] = "ONLINE" if agent["available_for_real_execution"] else "UNAVAILABLE"
    agents = [agent for agent in registered_agents if agent["available_for_real_execution"]]

    services: list[dict[str, Any]] = []
    if connect_service is not None:
        for service in getattr(connect_service, "list_user_services", lambda _id: [])(user_id or ""):
            services.append(
                {
                    "service_id": service.service_id,
                    "connector_id": service.connector_id,
                    "status": str(service.status),
                    "mode": str(service.mode),
                    "available_for_real_execution": _is_runtime_state(service.status, "CONNECTED") and _is_runtime_state(service.mode, "PRODUCTION"),
                }
            )

    result = {
        "platform_capabilities": [
            item for item in (platform_capabilities or [])
            if isinstance(item, dict)
        ],
        "agents": agents,
        "registered_agents": registered_agents,
        "tools": tools,
        "services": services,
        "rules": {
            "llm_may_not_execute_tools": True,
            "llm_may_not_claim_success_without_verified_result": True,
            "unknown_capability_action": "REFUSE_OR_EXPLAIN_LIMITATION",
            "question_is_not_action": True,
        },
    }
    return result


__all__ = [
    "build_capability_catalog",
    "compact_capability_catalog",
    "resolve_capability_request",
]
