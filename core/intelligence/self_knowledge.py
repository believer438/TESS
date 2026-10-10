"""État d'auto-connaissance dérivé du runtime de TESS.

Ce module ne contient aucune réponse métier. Il sépare les faits vérifiés que
le système peut transmettre au modèle, sans transformer une capacité en action
ni une intention en résultat.
"""

from __future__ import annotations

from typing import Any


def build_execution_state(
    *,
    requested: bool,
    catalog: dict[str, Any] | None = None,
    routed_agent_ids: list[str] | None = None,
    capability_resolution: dict[str, Any] | None = None,
    execution_results: list[dict[str, Any]] | None = None,
    verified_results: dict[str, Any] | None = None,
) -> dict[str, bool]:
    """Sépare les cinq états d'une capacité sans déduire une action du texte.

    ``capable`` décrit une capacité enregistrée et routée. ``available``
    dépend de son état runtime réel. ``requested`` vient de la décision
    d'intention. ``executed`` et ``verified`` ne peuvent venir que des
    retours backend : aucune formulation du modèle ne peut les activer.
    """
    catalog = catalog or {}
    routed = {str(item) for item in (routed_agent_ids or []) if str(item).strip()}
    resolution_matches = (
        capability_resolution.get("matches", [])
        if isinstance(capability_resolution, dict)
        else []
    )
    candidates: list[dict[str, Any]] = []
    for section in ("agents", "tools", "services"):
        items = catalog.get(section, [])
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("id") or item.get("service_id") or "")
            related_agents = {str(value) for value in item.get("agents", []) or []}
            if item_id in routed or related_agents.intersection(routed):
                candidates.append({**item, "_section": section})
    candidates.extend(
        item for item in resolution_matches
        if isinstance(item, dict)
    )
    executions = execution_results or []
    verified = verified_results or {}
    executed = any(
        isinstance(item, dict) and item.get("success") is True
        for item in executions
    )
    verified_execution = any(
        isinstance(item, dict) and item.get("verified") is True
        for item in executions
    )
    has_verified_payload = any(
        value not in (None, "", [], {})
        for value in verified.values()
    )
    available_services = [
        {
            key: item.get(key)
            for key in ("service_id", "connector_id", "status", "mode", "available_for_real_execution")
            if item.get(key) not in (None, "", [])
        }
        for item in list(catalog.get("services", []))[:6]
        if isinstance(item, dict)
    ]

    operational_candidates = [
        item for item in candidates
        if item.get("_section", item.get("section")) in {"tools", "services"}
    ]
    # Un agent enregistré sait raisonner/coordoner, mais sa présence ne
    # prouve pas qu'un connecteur ou un tool réel puisse exécuter l'action.
    # Une capacité demandée sans service opérationnel doit donc rester
    # explicitement indisponible, même si un agent correspondant est en ligne.
    availability_candidates = operational_candidates
    return {
        "capable": bool(candidates) or bool(routed),
        "available": any(
            item.get("available_for_real_execution") is True
            for item in availability_candidates
        ),
        "requested": bool(requested),
        "executed": executed,
        "verified": bool(executed and (verified_execution or has_verified_payload)),
    }


def build_self_knowledge(
    *,
    provider: str | None,
    model: str | None,
    state: str,
    catalog: dict[str, Any] | None = None,
    expose_capabilities: bool = False,
    verified_results: dict[str, Any] | None = None,
    execution_results: list[dict[str, Any]] | None = None,
    execution_state: dict[str, bool] | None = None,
    unknown: list[str] | None = None,
    verified_knowledge: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Construit l'état d'auto-connaissance depuis des preuves déjà validées."""
    catalog = catalog or {}
    verified_results = verified_results or {}
    execution_results = execution_results or []
    verified_knowledge = verified_knowledge or []

    capabilities: list[dict[str, Any]] = []
    if expose_capabilities:
        for section in ("platform_capabilities", "agents", "tools", "workflows"):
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
    available_services = [
        {
            key: item.get(key)
            for key in ("service_id", "connector_id", "status", "mode", "available_for_real_execution")
            if item.get(key) not in (None, "", [])
        }
        for item in list(catalog.get("services", []))[:6]
        if isinstance(item, dict)
    ]
    documented_facts = []
    identity_facts: dict[str, str] = {}
    for item in verified_knowledge:
        if not isinstance(item, dict):
            continue
        metadata = item.get("metadata")
        metadata = metadata if isinstance(metadata, dict) else {}
        status = str(metadata.get("verification_status") or "").casefold()
        knowledge_id = str(metadata.get("knowledge_id") or "")
        content = str(item.get("content") or "").strip()
        if (
            not content
            or status not in {"verified", "authoritative", "approved"}
            or not knowledge_id.startswith(("tess.identity.", "tess.mission.", "tess.architecture."))
        ):
            continue
        documented_facts.append({"id": knowledge_id, "fact": content[:1200]})
        identity_facts[knowledge_id] = content[:1200]

    registered_designs = [
        {
            key: item.get(key)
            for key in (
                "name", "description", "domains", "capabilities", "status",
                "implementation_status", "available_for_real_execution",
            )
            if item.get(key) not in (None, "", [])
        }
        for item in list(catalog.get("registered_agents", []))[:8]
        if isinstance(item, dict)
    ]
    full_name_fact = identity_facts.get("tess.identity.name", "")
    _, separator, full_name = full_name_fact.partition(" signifie ")
    if separator:
        full_name = full_name.strip().rstrip(".")
    else:
        full_name = full_name_fact

    return {
        "IDENTITY": {
            "name": "TESS",
            "role": "IA conçue pour comprendre les demandes et mobiliser les connaissances et outils disponibles.",
            **(
                {"full_name": full_name}
                if full_name
                else {}
            ),
            **(
                {"public_vision": identity_facts["tess.identity.public_vision"]}
                if "tess.identity.public_vision" in identity_facts
                else {}
            ),
        },
        "DOCUMENTED_SELF": documented_facts[:8],
        "CAPABILITIES": capabilities,
        "REGISTERED_DESIGNS": registered_designs,
        "AVAILABLE_NOW": {
            "llm_provider": provider,
            "llm_model": model,
            "capability_count": len(capabilities),
            "services": available_services,
        },
        "STATE": {"status": state},
        "VERIFIED_OUTCOME": {
            "execution_results": executions,
            "results": verified,
        },
        "ACTION_STATE": {
            key: bool(value)
            for key, value in (execution_state or {}).items()
            if key in {"capable", "available", "requested", "executed", "verified"}
        },
        "UNKNOWN": list(dict.fromkeys(str(item) for item in (unknown or []) if str(item).strip())),
        "KNOWLEDGE_LIMITS": [
            "Une définition ou un agent enregistré ne prouve pas qu'une action soit opérationnelle.",
            "Une action externe exige un outil ou service disponible et un résultat d'exécution vérifié.",
            "Une information absente de la connaissance vérifiée ou du catalogue runtime reste inconnue.",
        ],
    }


__all__ = ["build_execution_state", "build_self_knowledge"]
