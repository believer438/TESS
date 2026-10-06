"""État d'auto-connaissance dérivé du runtime de TESS.

Ce module ne contient aucune réponse métier. Il sépare les faits vérifiés que
le système peut transmettre au modèle, sans transformer une capacité en action
ni une intention en résultat.
"""

from __future__ import annotations

from typing import Any


def build_self_knowledge(
    *,
    provider: str | None,
    model: str | None,
    state: str,
    catalog: dict[str, Any] | None = None,
    expose_capabilities: bool = False,
    verified_results: dict[str, Any] | None = None,
    execution_results: list[dict[str, Any]] | None = None,
    unknown: list[str] | None = None,
) -> dict[str, Any]:
    """Construit les six couches à partir de données runtime déjà validées."""
    catalog = catalog or {}
    verified_results = verified_results or {}
    execution_results = execution_results or []

    capabilities: list[dict[str, Any]] = []
    if expose_capabilities:
        for section in ("agents", "tools", "workflows"):
            items = catalog.get(section)
            if not isinstance(items, list):
                continue
            capabilities.extend(
                {
                    key: item.get(key)
                    for key in (
                        "id", "name", "description", "status",
                        "available_for_real_execution",
                    )
                    if item.get(key) not in (None, "", [])
                }
                for item in items[:8]
                if isinstance(item, dict)
            )

    verified = {
        key: value
        for key, value in verified_results.items()
        if value not in (None, [], {}, "")
    }
    executions = [
        {
            key: item.get(key)
            for key in ("task_id", "agent_id", "success", "status")
            if item.get(key) not in (None, "", [])
        }
        for item in execution_results
        if isinstance(item, dict)
    ]

    return {
        "IDENTITY": {"name": "TESS", "role": "assistant conversationnel"},
        "CAPABILITIES": capabilities,
        "AVAILABLE_NOW": {
            "llm_provider": provider,
            "llm_model": model,
            "capability_count": len(capabilities),
        },
        "STATE": {"status": state},
        "VERIFIED_OUTCOME": {
            "execution_results": executions,
            "results": verified,
        },
        "UNKNOWN": list(dict.fromkeys(str(item) for item in (unknown or []) if str(item).strip())),
    }


__all__ = ["build_self_knowledge"]
