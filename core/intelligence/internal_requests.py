"""Résolution bornée des demandes internes produites par le dialogue LLM.

Ces demandes ne sont ni des ordres d'exécution ni un catalogue de scénarios.
Elles permettent au modèle de demander au runtime une vue ciblée de l'état
réel, sans recevoir toute la mémoire, toute la base de connaissances ou tout
le registre.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from core.knowledge.gate import assess_research_grounding

_ALLOWED_CONTEXT_FIELDS = frozenset(
    {
        "pending_case",
        "pending_case_summary",
        "request_context",
        "situation_state",
        "execution_state",
    }
)


def _context_projection(field: str, value: Any) -> Any:
    """Return a short view of a requested runtime field for dialogue."""
    if not isinstance(value, dict):
        return None
    if field == "request_context":
        return {
            key: value[key][:80] if isinstance(value[key], str) else value[key]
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
        missing = (
            collected.get("missing_information") if isinstance(collected, dict)
            else value.get("missing_information")
        )
        if isinstance(missing, list):
            result["missing_information"] = [item[:80] for item in missing[:8] if isinstance(item, str)]
        return result
    if field == "pending_case_summary":
        summary = value.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            return None
        result = {"summary": summary.strip()[:1200]}
        for key in ("status", "domain"):
            if isinstance(value.get(key), str):
                result[key] = value[key]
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


def compact_internal_resolution(
    resolution: dict[str, Any], *, cited_only: bool = False
) -> dict[str, Any]:
    """Project lookup results into a bounded dialogue context."""
    requests = resolution.get("requests")
    if not isinstance(requests, dict):
        return {"status": "not_requested", "requests": {}}
    compact: dict[str, Any] = {}
    for kind, value in requests.items():
        if kind not in {"knowledge", "memory", "context", "documents"} or not isinstance(value, dict):
            continue
        entry = {"status": str(value.get("status") or "unavailable")[:40]}
        if isinstance(value.get("query"), str):
            entry["query"] = value["query"][:500]
        if kind == "documents":
            catalog = value.get("catalog")
            if isinstance(catalog, list):
                entry["catalog"] = [
                    {key: item[key][:240] if isinstance(item[key], str) else item[key]
                     for key in ("document_id", "title", "citation", "source_type", "document_version", "chunk_count")
                     if key in item and isinstance(item[key], (str, int))}
                    for item in catalog[:10] if isinstance(item, dict)
                ]
                if type(value.get("next_offset")) is int:
                    entry["next_offset"] = value["next_offset"]
            if isinstance(value.get("sections"), list):
                entry["document_id"] = str(value.get("document_id") or "")[:255]
                entry["sections"] = [
                    {"title": section["title"][:160], "chunk_index": section["chunk_index"]}
                    for section in value["sections"][:20] if isinstance(section, dict)
                    and isinstance(section.get("title"), str) and type(section.get("chunk_index")) is int
                ]
                if type(value.get("next_offset")) is int:
                    entry["next_offset"] = value["next_offset"]
            excerpt = value.get("excerpt")
            if isinstance(excerpt, dict):
                meta = excerpt.get("metadata") if isinstance(excerpt.get("metadata"), dict) else {}
                entry["excerpt"] = {
                    "content": str(excerpt.get("content") or "")[:2000],
                    "metadata": {
                        key: str(meta[key])[:240] for key in (
                            "document_id", "chunk_index", "document_version", "citation", "verification_status"
                        ) if key in meta
                    },
                }
        elif kind in {"knowledge", "memory"}:
            key = "evidence" if kind == "knowledge" else "matches"
            items = value.get(key)
            items = items if isinstance(items, list) else []
            if cited_only and kind == "knowledge":
                items = [item for item in items if assess_research_grounding([item]).has_authoritative_evidence]
                if not items:
                    entry["status"] = "unavailable"
            entry[key] = [
                {
                    "id": str(item.get("id") or "")[:160],
                    "content": str(item.get("content") or "")[:700],
                    "metadata": {
                        name: str(item["metadata"][name])[:240]
                        for name in ("knowledge_id", "source_id", "source", "citation", "verification_status")
                        if isinstance(item.get("metadata"), dict) and name in item["metadata"]
                    },
                }
                for item in items[:3]
                if isinstance(item, dict)
            ]
        elif isinstance(value.get("state"), dict):
            entry["state"] = {
                field: projection
                for field, data in value["state"].items()
                if field in _ALLOWED_CONTEXT_FIELDS
                and (projection := _context_projection(field, data))
            }
        compact[kind] = entry
    return {"status": "resolved", "requests": compact}


async def resolve_internal_requests(
    *,
    knowledge_request: dict[str, Any] | None = None,
    memory_request: dict[str, Any] | None = None,
    context_request: dict[str, Any] | None = None,
    current_memory: list[dict[str, Any]] | None = None,
    current_context: dict[str, Any] | None = None,
    retrieve_memory: Callable[..., Awaitable[list[dict[str, Any]]]] | None = None,
    retrieve_documents: Callable[..., Awaitable[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Resolve only the abstract requests emitted by the dialogue model.

    Retrieval is always scoped to the current user/session by the callback
    supplied by the API facade. An absent query is reported explicitly rather
    than guessed from keywords or silently replaced by all available data.
    """
    resolved: dict[str, Any] = {}

    if isinstance(knowledge_request, dict):
        if "catalog" in knowledge_request or "document_id" in knowledge_request:
            resolved["documents"] = (
                await retrieve_documents(request=knowledge_request)
                if retrieve_documents else {"status": "unavailable"}
            )
        elif not (query := _query(knowledge_request)):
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


__all__ = ["compact_internal_resolution", "resolve_internal_requests"]
