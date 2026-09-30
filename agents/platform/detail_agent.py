"""DetailAgent — enrichit et détaille les specs YAML pour les autres agents."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agents.base.agent import (
    AgentDefinition,
    AgentHandleInput,
    AgentHandleResult,
    BaseAgent,
)

SPECS_DIR = Path(__file__).resolve().parent.parent / "specs"

_ENRICHMENT_TEMPLATE: dict[str, Any] = {
    "workflows": [],
    "integrations": [],
    "human_escalation_rules": [],
    "data_requirements": [],
    "evaluation_scenarios": [],
    "phase_notes": "Compléter via DetailAgent avant activation Phase 1+.",
}


def _parse_simple_yaml(text: str) -> dict[str, Any]:
    """Parse YAML minimal sans dépendance externe (clés scalaires et listes)."""
    result: dict[str, Any] = {}
    current_key: str | None = None
    current_list: list[str] | None = None

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        if not line.strip() or line.strip().startswith("#"):
            continue
        stripped = line.strip()
        if stripped.startswith("- ") and current_key and current_list is not None:
            current_list.append(stripped[2:].strip().strip('"').strip("'"))
            continue
        if ":" in stripped and not stripped.startswith("-"):
            if current_key and current_list is not None:
                result[current_key] = current_list
            key, _, value = stripped.partition(":")
            current_key = key.strip()
            value = value.strip()
            if not value:
                current_list = []
            else:
                current_list = None
                if value.startswith("[") and value.endswith("]"):
                    inner = value[1:-1].strip()
                    result[current_key] = (
                        [v.strip().strip('"').strip("'") for v in inner.split(",") if v.strip()]
                        if inner
                        else []
                    )
                else:
                    result[current_key] = value.strip('"').strip("'")
    if current_key and current_list is not None:
        result[current_key] = current_list
    return result


def _normalize_agent_id(raw: str) -> str:
    agent_id = raw.strip().lower().replace("_", "-")
    if not agent_id.endswith("-agent"):
        agent_id = f"{agent_id}-agent"
    return agent_id


@dataclass
class DetailAgent(BaseAgent):
    """Meta-agent — lit specs/ et produit une spec enrichie pour développement."""

    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, None)
        self._definition = AgentDefinition(
            id="detail-agent",
            name="DetailAgent",
            domain="platform",
            description=(
                "Enrichit et détaille les spécifications YAML des agents TESS "
                "pour accélérer l'implémentation Phase 1+."
            ),
            permissions=["platform:read", "platform:spec", "agents:read"],
            tools=["load_spec", "enrich_spec", "list_specs", "validate_spec"],
            scope=["platform", "architecture", "agents"],
            can=[
                "charger une spec YAML depuis agents/specs/",
                "enrichir une spec avec workflows, escalade et exigences data",
                "lister les specs disponibles et signaler les champs manquants",
                "proposer un gabarit de spec pour un nouvel agent",
            ],
            cannot=[
                "accéder directement aux intégrations ou bases externes",
                "confirmer achat, paiement, appel ou urgence (Phase 0)",
                "contourner PolicyEngine ou permissions",
                "exposer des secrets ou identifiants",
                "modifier le registre Core ou activer un agent en production",
            ],
            priority_handling=["P4"],
            risk_level="LOW",
            keywords=[
                "spec", "specification", "détail", "enrichir", "manifest",
                "agent spec", "yaml", "architecture", "développement",
            ],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    def _spec_path(self, agent_id: str) -> Path:
        return SPECS_DIR / f"{agent_id}.yaml"

    def _load_spec(self, agent_id: str) -> tuple[dict[str, Any] | None, str | None]:
        path = self._spec_path(agent_id)
        if not path.is_file():
            return None, f"Spec introuvable: {path.name}"
        text = path.read_text(encoding="utf-8")
        return _parse_simple_yaml(text), text

    def _enrich(self, base: dict[str, Any]) -> dict[str, Any]:
        enriched = dict(base)
        for key, default in _ENRICHMENT_TEMPLATE.items():
            if key not in enriched or not enriched[key]:
                enriched[key] = default
        if "priority" not in enriched:
            enriched["priority"] = enriched.get("priority_handling", ["P3"])[0]
        if "status" not in enriched:
            enriched["status"] = "PLANNED"
        if "missing_fields" not in enriched:
            required = ["id", "domain", "permissions", "tools", "can", "cannot", "workflows"]
            enriched["missing_fields"] = [f for f in required if f not in base or not base[f]]
        return enriched

    def _list_specs(self) -> list[str]:
        if not SPECS_DIR.is_dir():
            return []
        return sorted(p.stem for p in SPECS_DIR.glob("*.yaml"))

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        action = input.context.get("action", "enrich")
        target = input.context.get("target_agent_id") or input.intent
        agent_id = _normalize_agent_id(str(target))

        if action == "list":
            specs = self._list_specs()
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="ACCEPTED",
                message=f"{len(specs)} specs disponibles dans agents/specs/.",
                output={"specs": specs, "count": len(specs)},
            )

        base, raw_text = self._load_spec(agent_id)
        if base is None:
            template = {
                "id": agent_id,
                "domain": "unknown",
                "permissions": [f"{agent_id.replace('-agent', '')}:read"],
                "tools": [],
                "can": ["à définir"],
                "cannot": _ENRICHMENT_TEMPLATE.get("phase_notes", ""),
                "workflows": [],
                "priority": "P3",
            }
            enriched = self._enrich(template)
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="ACCEPTED",
                message=f"Gabarit généré pour {agent_id} (spec absente).",
                output={"agent_id": agent_id, "enriched_spec": enriched, "exists": False},
            )

        enriched = self._enrich(base)
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=f"Spec enrichie pour {agent_id}.",
            output={
                "agent_id": agent_id,
                "exists": True,
                "enriched_spec": enriched,
                "raw_spec_lines": len(raw_text.splitlines()) if raw_text else 0,
            },
        )


detail_agent = DetailAgent()
