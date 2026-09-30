"""TESS Skills — registre de plugins (système extensible).

Chaque skill déclare permissions, tools et connecteur associé.
Pattern plug-and-play aligné sur AgentPlugin du Core TypeScript.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


class SkillStatus(str, Enum):
    DRAFT = "draft"
    VALIDATED = "validated"
    PUBLISHED = "published"
    DISABLED = "disabled"


@dataclass(frozen=True)
class SkillManifest:
    """Manifeste d'une skill TESS (plugin développeur)."""

    skill_id: str
    name: str
    version: str
    description: str
    connector_id: str
    permissions: list[str]
    tools: list[str]
    status: SkillStatus = SkillStatus.DRAFT
    author: str = "tess-platform"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "skill_id": self.skill_id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "connector_id": self.connector_id,
            "permissions": self.permissions,
            "tools": self.tools,
            "status": self.status.value,
            "author": self.author,
            "metadata": self.metadata,
        }


SkillHandler = Callable[[dict[str, Any]], dict[str, Any]]


@dataclass
class RegisteredSkill:
    manifest: SkillManifest
    handler: SkillHandler | None = None


class SkillRegistry:
    """Registre central des skills — enregistrement dynamique."""

    def __init__(self) -> None:
        self._skills: dict[str, RegisteredSkill] = {}

    def register(
        self,
        manifest: SkillManifest,
        handler: SkillHandler | None = None,
    ) -> None:
        if manifest.skill_id in self._skills:
            raise ValueError(f"Skill déjà enregistrée : {manifest.skill_id}")
        self._skills[manifest.skill_id] = RegisteredSkill(
            manifest=manifest, handler=handler
        )

    def get(self, skill_id: str) -> RegisteredSkill | None:
        return self._skills.get(skill_id)

    def list_skills(
        self,
        *,
        status: SkillStatus | None = None,
        connector_id: str | None = None,
    ) -> list[SkillManifest]:
        results = [s.manifest for s in self._skills.values()]
        if status is not None:
            results = [m for m in results if m.status == status]
        if connector_id is not None:
            results = [m for m in results if m.connector_id == connector_id]
        return results

    def invoke(self, skill_id: str, params: dict[str, Any]) -> dict[str, Any]:
        registered = self.get(skill_id)
        if registered is None:
            raise KeyError(f"Skill inconnue : {skill_id}")
        if registered.manifest.status == SkillStatus.DISABLED:
            raise PermissionError(f"Skill désactivée : {skill_id}")
        if registered.handler is None:
            return {
                "skill_id": skill_id,
                "status": "NO_HANDLER",
                "manifest": registered.manifest.to_dict(),
            }
        return registered.handler(params)


def _bootstrap_default_skills(registry: SkillRegistry) -> None:
    """Skills Phase 0 — alignées sur les connecteurs existants."""
    defaults = [
        SkillManifest(
            skill_id="hospital_search",
            name="Hospital Search",
            version="0.1.0",
            description="Recherche d'hôpitaux et contacts d'urgence à Goma",
            connector_id="hospital",
            permissions=["location", "health:read"],
            tools=["search_hospitals", "get_contact", "request_callback"],
            status=SkillStatus.VALIDATED,
        ),
        SkillManifest(
            skill_id="banking_read",
            name="Banking Read",
            version="0.1.0",
            description="Lecture solde et transactions (MOCK)",
            connector_id="banking",
            permissions=["banking:read"],
            tools=["read_balance", "read_transactions", "payment_status"],
            status=SkillStatus.DRAFT,
        ),
        SkillManifest(
            skill_id="goma_maps",
            name="Goma Maps",
            version="0.1.0",
            description="Géolocalisation locale Goma — TESS Local Map",
            connector_id="maps",
            permissions=["location"],
            tools=["geocode", "reverse_geocode", "search_places"],
            status=SkillStatus.VALIDATED,
        ),
        SkillManifest(
            skill_id="smart_home_control",
            name="Smart Home Control",
            version="0.1.0",
            description="Contrôle appareils connectés et scénarios domotiques",
            connector_id="smart_home",
            permissions=["home:control"],
            tools=["list_devices", "set_device_state", "run_scene"],
            status=SkillStatus.DRAFT,
        ),
        SkillManifest(
            skill_id="emergency_report",
            name="Emergency Report",
            version="0.1.0",
            description="Signalement et suivi d'incidents d'urgence",
            connector_id="emergency",
            permissions=["location", "emergency:report"],
            tools=["report_incident", "get_incident_status", "dispatch"],
            status=SkillStatus.VALIDATED,
        ),
    ]
    for manifest in defaults:
        registry.register(manifest)


_SKILL_REGISTRY: SkillRegistry | None = None


def get_skill_registry() -> SkillRegistry:
    global _SKILL_REGISTRY
    if _SKILL_REGISTRY is None:
        _SKILL_REGISTRY = SkillRegistry()
        _bootstrap_default_skills(_SKILL_REGISTRY)
    return _SKILL_REGISTRY


def register_skill(manifest: SkillManifest, handler: SkillHandler | None = None) -> None:
    """API publique d'enregistrement — équivalent register() des agents."""
    get_skill_registry().register(manifest, handler)
