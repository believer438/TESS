"""Résolution bornée des demandes internes produites par le dialogue LLM.

Ces demandes ne sont ni des ordres d'exécution ni un catalogue de scénarios.
Elles permettent au modèle de demander au runtime une vue ciblée de l'état
réel, sans recevoir toute la mémoire, toute la base de connaissances ou tout
le registre.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

_ALLOWED_CONTEXT_FIELDS = frozenset(
    {"pending_case", "request_context", "situation_state", "execution_state"}
)


def _context_projection(field: str, value: Any) -> Any:
    """Return a short view of a requested runtime field for dialogue."""
    if not isinstance(value, dict):
        return None
    if field == "request_context":
        return {
            key: value[key]
            for key in ("mode", "analysis_mode", "long_thinking", "history_dependent")
            if key in value and isinstance(value[key], (str, bool))
        }
    if field == "pending_case":
        result = {
            key: value[key]
            for key in ("case_id", "status", "domain")
            if isinstance(value.get(key), str)
        }
        collected = value.get("collected")
        missing = collected.get("missing_information") if isinstance(collected, dict) else None
        if isinstance(missing, list):
            result["missing_information"] = [item[:80] for item in missing[:8] if isinstance(item, str)]
        return result
    if field == "execution_state":
        return {
            key: value[key]
            for key in ("capable", "available", "requested", "executed", "verified")
            if isinstance(value.get(key), bool)
        }
    return {
        key: value[key]
        for key in ("status", "domain", "phase")
        if isinstance(value.get(key), (str, bool))
    }


def _query(request: dict[str, Any]) -> str:
    return " ".join(
        str(request.get(key, "")).strip()
        for key in ("query", "topic", "question", "subject", "goal", "reason")
        if str(request.get(key, "")).strip()
    )[:500]


async def resolve_internal_requests(
    *,
    knowledge_request: dict[str, Any] | None = None,
    memory_request: dict[str, Any] | None = None,
    context_request: dict[str, Any] | None = None,
    current_memory: list[dict[str, Any]] | None = None,
    current_context: dict[str, Any] | None = None,
    retrieve_memory: Callable[..., Awaitable[list[dict[str, Any]]]] | None = None,
) -> dict[str, Any]:
    """Resolve only the abstract requests emitted by the dialogue model.

    Retrieval is always scoped to the current user/session by the callback
    supplied by the API facade. An absent query is reported explicitly rather
    than guessed from keywords or silently replaced by all available data.
    """
    resolved: dict[str, Any] = {}

    if isinstance(knowledge_request, dict):
        query = _query(knowledge_request)
        if not query:
            resolved["knowledge"] = {"status": "needs_query", "evidence": []}
        else:
            evidence = await retrieve_memory(query=query, top_k=5) if retrieve_memory else list(current_memory or [])
            verified = [
                item for item in evidence
                if isinstance(item, dict)
                and isinstance(item.get("metadata"), dict)
                and item["metadata"].get("verification_status") == "verified"
            ]
            resolved["knowledge"] = {
                "status": "available" if verified else "unavailable",
                "query": query,
                "evidence": verified[:5],
            }

    if isinstance(memory_request, dict):
        query = _query(memory_request)
        if not query:
            resolved["memory"] = {"status": "needs_query", "matches": []}
        else:
            matches = await retrieve_memory(query=query, top_k=5) if retrieve_memory else list(current_memory or [])
            resolved["memory"] = {
                "status": "available" if matches else "unavailable",
                "query": query,
                "matches": matches[:5],
            }

    if isinstance(context_request, dict):
        fields = context_request.get("fields") or context_request.get("scope") or []
        if isinstance(fields, str):
            fields = [fields]
        source = current_context or {}
        if not isinstance(fields, list) or not fields:
            # A missing scope must not expose the complete context envelope.
            resolved["context"] = {"status": "needs_scope", "state": {}}
        else:
            requested_fields = list(
                dict.fromkeys(
                    field.strip()
                    for field in fields
                    if isinstance(field, str) and field.strip() in _ALLOWED_CONTEXT_FIELDS
                )
            )[:3]
            state = {
                field: projection
                for field in requested_fields
                if field in source
                and (projection := _context_projection(field, source[field]))
            }
            resolved["context"] = {
                "status": "available" if state else "unavailable",
                "state": state,
            }

    if not resolved:
        return {"status": "not_requested", "requests": {}}
    return {
        "status": "resolved",
        "requests": resolved,
        "has_verified_data": any(
            value.get("status") == "available"
            and bool(value.get("evidence") or value.get("matches") or value.get("state"))
            for value in resolved.values()
        ),
    }


__all__ = ["resolve_internal_requests"]
