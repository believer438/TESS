#!/usr/bin/env python3
"""
Génère un manifest.yaml par agent TESS existant dans agents/manifests/.

Usage (depuis T.E.S.S/) :
    PYTHONPATH=. python tools/generate_manifests.py
    PYTHONPATH=. python tools/generate_manifests.py --dry-run
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
MANIFESTS_DIR = ROOT / "agents" / "manifests"
SPECS_DIR = ROOT / "agents" / "specs"

TEAM_BY_DOMAIN: dict[str, dict[str, str]] = {
    "core": {"team": "Core / Platform", "squad_id": "SQUAD_CORE"},
    "emergency": {"team": "Urgence & Sécurité", "squad_id": "SQUAD_EMERGENCY"},
    "medical": {"team": "Urgence & Sécurité", "squad_id": "SQUAD_EMERGENCY"},
    "ville": {"team": "Geo / Ville", "squad_id": "SQUAD_GEO"},
    "education": {"team": "Education", "squad_id": "SQUAD_EDUCATION"},
    "commerce": {"team": "Commerce", "squad_id": "SQUAD_COMMERCE"},
    "finance": {"team": "Integrations / Finance", "squad_id": "SQUAD_INTEGRATIONS"},
    "juridique": {"team": "Juridique", "squad_id": "SQUAD_LEGAL"},
    "maison": {"team": "Home / IoT", "squad_id": "SQUAD_HOME"},
    "communication": {"team": "Voice / Communication", "squad_id": "SQUAD_VOICE"},
    "mobile": {"team": "Mobile", "squad_id": "SQUAD_MOBILE"},
    "agriculture": {"team": "Domain Experts", "squad_id": "SQUAD_DOMAIN"},
    "transport": {"team": "Domain Experts", "squad_id": "SQUAD_DOMAIN"},
    "government": {"team": "Domain Experts", "squad_id": "SQUAD_DOMAIN"},
    "tourism": {"team": "Domain Experts", "squad_id": "SQUAD_DOMAIN"},
    "analytics": {"team": "QA / Evaluation", "squad_id": "SQUAD_QA"},
    "live": {"team": "City Intelligence", "squad_id": "SQUAD_CITY"},
    "edge": {"team": "City Intelligence", "squad_id": "SQUAD_CITY"},
    "drone": {"team": "City Intelligence", "squad_id": "SQUAD_CITY"},
    "platform": {"team": "Core / Platform", "squad_id": "SQUAD_CORE"},
    "surveillance": {"team": "Security / Infra (SRE)", "squad_id": "SQUAD_INFRA"},
}

DOMAIN_ORCHESTRATOR: dict[str, str] = {
    "ville": "ville-orchestrator",
    "education": "education-orchestrator",
    "commerce": "commerce-orchestrator",
    "maison": "maison-orchestrator",
    "finance": "finance-orchestrator",
    "juridique": "juridique-orchestrator",
    "communication": "communication-orchestrator",
    "emergency": "emergency-agent",
    "surveillance": "surveillance-orchestrator",
}

ORCHESTRATOR_MEMBERS: dict[str, list[str]] = {
    "ville-orchestrator": [
        "traffic-agent",
        "mobility-agent",
        "mapping-agent",
        "local-knowledge-agent",
        "infrastructure-agent",
        "weather-agent",
    ],
    "education-orchestrator": [
        "university-agent",
        "school-agent",
        "student-agent",
        "academic-agent",
    ],
    "commerce-orchestrator": [
        "marketplace-agent",
        "product-search-agent",
        "order-agent",
        "delivery-agent",
    ],
    "maison-orchestrator": ["home-agent", "iot-agent", "device-agent"],
    "finance-orchestrator": ["banking-agent", "payment-agent", "fraud-detection-agent"],
    "juridique-orchestrator": ["legal-agent", "complaint-agent", "case-management-agent"],
    "communication-orchestrator": [
        "call-agent",
        "messaging-agent",
        "translation-agent",
        "notification-agent",
    ],
    "emergency-agent": [
        "fire-agent",
        "medical-agent",
        "location-agent",
        "communication-agent",
        "crisis-communication-agent",
    ],
    "surveillance-orchestrator": [
        "health-monitor-agent",
        "system-monitor-agent",
        "mission-monitor-agent",
        "security-monitor-agent",
        "watchdog-agent",
    ],
}

PLATFORM_DEPENDENCIES = [
    "policy-engine",
    "permission-engine",
    "audit-agent",
]

WORKFLOW_BY_AGENT: dict[str, list[dict[str, Any]]] = {
    "emergency-agent": [
        {"id": "fire_incident", "file": "agents/emergency/workflows/fire_incident.py"},
        {"id": "medical_emergency", "file": "agents/emergency/workflows/medical_emergency.py"},
    ],
}

DEFAULT_ORCHESTRATOR_WORKFLOW = [
    {
        "id": "domain_capability_routing",
        "steps": ["intent_match", "sub_agent_selection", "delegation", "result_aggregation"],
    }
]


def _load_spec(agent_id: str) -> dict[str, Any]:
    spec_path = SPECS_DIR / f"{agent_id}.yaml"
    if not spec_path.is_file():
        return {}
    with spec_path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    return data if isinstance(data, dict) else {}


def _infer_dependencies(agent_id: str, domain: str, is_orchestrator: bool) -> list[str]:
    deps: list[str] = []

    if is_orchestrator and agent_id in ORCHESTRATOR_MEMBERS:
        deps.extend(ORCHESTRATOR_MEMBERS[agent_id])

    orchestrator_id = DOMAIN_ORCHESTRATOR.get(domain)
    if orchestrator_id and agent_id != orchestrator_id and not is_orchestrator:
        deps.append(orchestrator_id)

    if domain == "core" and agent_id not in {"audit-agent", "security-agent"}:
        deps.extend(["reasoning-agent", "planning-agent"])
    elif domain not in {"core", "platform", "surveillance"}:
        deps.extend(PLATFORM_DEPENDENCIES)

    if domain == "surveillance" and agent_id != "surveillance-orchestrator":
        deps.append("surveillance-orchestrator")

    seen: set[str] = set()
    ordered: list[str] = []
    for item in deps:
        if item not in seen and item != agent_id:
            seen.add(item)
            ordered.append(item)
    return ordered


def _infer_workflows(agent_id: str, spec: dict[str, Any], is_orchestrator: bool) -> list[Any]:
    if spec.get("workflows"):
        return spec["workflows"]
    if agent_id in WORKFLOW_BY_AGENT:
        return WORKFLOW_BY_AGENT[agent_id]
    if is_orchestrator or agent_id.endswith("-orchestrator"):
        return DEFAULT_ORCHESTRATOR_WORKFLOW
    return []


def _definition_to_manifest(defn: Any) -> dict[str, Any]:
    team_info = TEAM_BY_DOMAIN.get(defn.domain, {"team": "Transverse", "squad_id": "SQUAD_TRANSVERSE"})
    spec = _load_spec(defn.id)
    is_orchestrator = bool(getattr(defn, "has_mini_orchestrator", False))

    manifest: dict[str, Any] = {
        "id": defn.id,
        "name": defn.name,
        "domain": defn.domain,
        "team": team_info["team"],
        "squad_id": team_info["squad_id"],
        "version": getattr(defn, "version", spec.get("version", "0.1.0")),
        "description": defn.description,
        "status": getattr(defn, "status", spec.get("status", "ENABLED")),
        "risk_level": defn.risk_level,
        "permissions": list(defn.permissions),
        "tools": list(defn.tools),
        "scope": list(defn.scope),
        "can": list(defn.can),
        "cannot": list(defn.cannot),
        "dependencies": _infer_dependencies(defn.id, defn.domain, is_orchestrator),
        "workflows": _infer_workflows(defn.id, spec, is_orchestrator),
        "capabilities": spec.get("capabilities") or list(defn.keywords) or [],
        "priority_handling": list(defn.priority_handling),
        "has_mini_orchestrator": is_orchestrator,
        "keywords": list(defn.keywords),
        "owner": spec.get("owner", f"squad-{defn.domain}"),
        "health_endpoint": f"/api/v1/agents/{defn.id}/health",
        "execution_endpoint": f"/api/v1/agents/{defn.id}/execute",
    }

    if spec.get("human_escalation_rules"):
        manifest["human_escalation_rules"] = spec["human_escalation_rules"]
    if spec.get("requires_human_for"):
        manifest["requires_human_for"] = spec["requires_human_for"]
    if spec.get("data_requirements"):
        manifest["data_requirements"] = spec["data_requirements"]

    source_spec = SPECS_DIR / f"{defn.id}.yaml"
    if source_spec.is_file():
        manifest["spec_source"] = str(source_spec.relative_to(ROOT)).replace("\\", "/")

    return manifest


def _collect_agents() -> list[Any]:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    from agents.bootstrap import bootstrap_all_agents

    from agents.surveillance.health_monitor_agent import HealthMonitorAgent
    from agents.surveillance.mission_monitor_agent import MissionMonitorAgent
    from agents.surveillance.security_monitor_agent import SecurityMonitorAgent
    from agents.surveillance.system_monitor_agent import SystemMonitorAgent
    from agents.surveillance.watchdog_agent import WatchdogAgent
    from agents.surveillance.orchestrator import SurveillanceOrchestrator

    boot = bootstrap_all_agents()
    agents = [
        boot.agent_registry.get(defn.id)
        for defn in boot.agent_registry.list_definitions()
        if boot.agent_registry.get(defn.id) is not None
    ]

    surveillance_instances = [
        HealthMonitorAgent(),
        SystemMonitorAgent(),
        MissionMonitorAgent(),
        SecurityMonitorAgent(),
        WatchdogAgent(),
        SurveillanceOrchestrator(),
    ]
    known_ids = {agent.definition.id for agent in agents}
    for agent in surveillance_instances:
        if agent.definition.id not in known_ids:
            agents.append(agent)
            known_ids.add(agent.definition.id)

    return sorted(agents, key=lambda item: (item.definition.domain, item.definition.id))


def generate_manifests(*, dry_run: bool = False) -> list[Path]:
    agents = _collect_agents()
    written: list[Path] = []

    if not dry_run:
        MANIFESTS_DIR.mkdir(parents=True, exist_ok=True)

    for agent in agents:
        manifest = _definition_to_manifest(agent.definition)
        out_path = MANIFESTS_DIR / f"{agent.definition.id}.yaml"
        if dry_run:
            print(f"[dry-run] {out_path.name} — {manifest['team']} / {manifest['domain']}")
        else:
            with out_path.open("w", encoding="utf-8") as handle:
                yaml.safe_dump(
                    manifest,
                    handle,
                    allow_unicode=True,
                    sort_keys=False,
                    default_flow_style=False,
                )
        written.append(out_path)

    index = {
        "generated_by": "tools/generate_manifests.py",
        "agent_count": len(written),
        "agents": [
            {
                "id": agent.definition.id,
                "domain": agent.definition.domain,
                "team": TEAM_BY_DOMAIN.get(agent.definition.domain, {}).get("team", "Transverse"),
                "manifest": f"agents/manifests/{agent.definition.id}.yaml",
            }
            for agent in agents
        ],
    }
    index_path = MANIFESTS_DIR / "registry.json"
    if dry_run:
        print(f"[dry-run] registry.json — {len(written)} agents")
    else:
        import json

        index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(index_path)

    return written


def main() -> int:
    parser = argparse.ArgumentParser(description="Génère les manifests agents TESS")
    parser.add_argument("--dry-run", action="store_true", help="Affiche sans écrire")
    args = parser.parse_args()

    paths = generate_manifests(dry_run=args.dry_run)
    action = "Prévisualisation" if args.dry_run else "Génération"
    print(f"{action} terminée : {len(paths)} fichier(s) manifest (+ registry.json si écrit).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
