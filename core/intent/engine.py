"""Intent Engine — classification intent, gravité et agents requis."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from pathlib import Path

import yaml

from core.types.common import RiskLevel
from core.types.context_models import IntentResult, IntentSeverity


@dataclass(frozen=True)
class WorkflowTrigger:
    workflow_id: str
    domain: str
    priority: str
    keywords: tuple[str, ...]
    risk_level: RiskLevel
    agents: tuple[str, ...]


class IntentEngine:
    """
    Transforme le langage naturel en intent structuré :
    type, domaine, risque, gravité, agents requis, workflow suggéré.
    """

    WORKFLOW_FILES = (
        "fire_incident",
        "medical_emergency",
        "traffic_query",
        "abuse_report",
        "navigation",
        "home_automation",
        "banking_query",
    )

    DOMAIN_AGENTS: dict[str, list[str]] = {
        "emergency": ["fire-agent", "emergency-agent", "location-agent"],
        "medical": ["medical-agent", "location-agent", "emergency-agent"],
        "traffic": ["traffic-agent", "location-agent", "mapping-agent"],
        "legal": ["legal-agent", "security-agent", "audit-agent"],
        "mapping": ["location-agent", "mapping-agent", "traffic-agent"],
        "home": ["home-agent", "security-agent"],
        "banking": ["banking-agent", "security-agent", "audit-agent"],
        "commerce": ["commerce-orchestrator"],
        "general": ["supervisor-agent"],
    }

    INTENT_TYPES: dict[str, tuple[str, ...]] = {
        "report_emergency": ("incendie", "fire", "feu", "fumée", "urgence"),
        "medical_request": ("ambulance", "médical", "medical", "hôpital", "hospital", "santé"),
        "traffic_query": ("trafic", "traffic", "embouteillage", "circulation"),
        "report_abuse": ("signalement", "abus", "harcelement", "violence"),
        "navigate": ("navigation", "naviguer", "itinéraire", "route", "emmène", "emmene"),
        "home_control": ("domotique", "lumière", "allumer", "éteindre", "porte"),
        "banking_query": ("banque", "banking", "solde", "compte", "virement", "paiement"),
        "commerce_search": (
            "produit", "article", "catalogue", "prix", "offre", "sac", "chaussure",
            "téléphone", "iphone", "android", "ordinateur", "acheter", "shopping",
            "marketplace", "boutique", "vendeur", "panier", "coupon", "promo",
            "note", "avis", "étoile", "rating", "reviews",
            "catégorie", "marque",
        ),
        "find_place": ("trouve", "cherche", "où", "ou est"),
        "call_contact": ("appelle", "appeler", "téléphone", "telephone"),
    }

    def __init__(self, workflows_dir: Path | None = None) -> None:
        root = Path(__file__).resolve().parents[2]
        self.workflows_dir = workflows_dir or (root / "workflows")
        self._triggers = self._load_triggers()

    def _load_triggers(self) -> list[WorkflowTrigger]:
        triggers: list[WorkflowTrigger] = []
        for name in self.WORKFLOW_FILES:
            path = self.workflows_dir / f"{name}.yaml"
            if not path.exists():
                continue
            with path.open(encoding="utf-8") as f:
                data = yaml.safe_load(f)
            agents = tuple(a["id"] for a in data.get("agents", []))
            kw = data.get("triggers", {}).get("keywords", [])
            risk = RiskLevel[data.get("triggers", {}).get("risk_level", "LOW")]
            triggers.append(
                WorkflowTrigger(
                    workflow_id=data["id"],
                    domain=data.get("domain", "general"),
                    priority=data.get("priority", "P4"),
                    keywords=tuple(kw),
                    risk_level=risk,
                    agents=agents,
                )
            )
        return triggers

    def classify(self, text: str, *, resolved_text: str | None = None) -> IntentResult:
        source = (resolved_text or text).lower()
        raw_lower = text.lower()

        workflow_match = self._match_workflow(source)
        intent_type = self._detect_intent_type(source)
        domain = workflow_match.domain if workflow_match else self._infer_domain(intent_type)
        risk = workflow_match.risk_level if workflow_match else self._infer_risk(source)
        severity = self._risk_to_severity(risk, domain)
        agents = list(workflow_match.agents) if workflow_match else self.DOMAIN_AGENTS.get(domain, ["supervisor-agent"])
        location_required = self._needs_location(intent_type, source)
        requires_confirmation = risk in (RiskLevel.HIGH, RiskLevel.CRITICAL) or intent_type in (
            "banking_query",
            "home_control",
        )

        confidence = 0.92 if workflow_match else 0.65
        if workflow_match and any(k in raw_lower for k in workflow_match.keywords):
            confidence = 0.95

        return IntentResult(
            intent_id=f"int_{uuid.uuid4().hex[:12]}",
            raw_text=text,
            intent_type=intent_type,
            classified_domain=domain,
            confidence=confidence,
            risk_level=risk,
            severity=severity,
            requires_confirmation=requires_confirmation,
            location_required=location_required,
            required_agents=agents,
            suggested_workflow=workflow_match.workflow_id if workflow_match else None,
            metadata={
                "resolved_text": resolved_text,
                "priority": workflow_match.priority if workflow_match else "P4",
            },
        )

    def _match_workflow(self, text: str) -> WorkflowTrigger | None:
        best: WorkflowTrigger | None = None
        best_score = 0
        for trigger in self._triggers:
            score = sum(1 for kw in trigger.keywords if kw.lower() in text)
            if score > best_score:
                best_score = score
                best = trigger
        return best

    def _detect_intent_type(self, text: str) -> str:
        for intent_type, keywords in self.INTENT_TYPES.items():
            if any(k in text for k in keywords):
                return intent_type
        if re.search(r"\bl[àa]-bas\b", text):
            return "navigate"
        if re.search(r"\b(appelle-le|appelle-la|l'appeler)\b", text):
            return "call_contact"
        return "general_query"

    @staticmethod
    def _infer_domain(intent_type: str) -> str:
        mapping = {
            "report_emergency": "emergency",
            "medical_request": "medical",
            "traffic_query": "traffic",
            "report_abuse": "legal",
            "navigate": "mapping",
            "home_control": "home",
            "banking_query": "banking",
            "commerce_search": "commerce",
            "find_place": "mapping",
            "call_contact": "communication",
        }
        return mapping.get(intent_type, "general")

    @staticmethod
    def _infer_risk(text: str) -> RiskLevel:
        critical = ("incendie", "fire", "urgence vitale", "mort", "sang")
        high = ("ambulance", "agression", "vol armé", "virement", "paiement")
        medium = ("trafic", "domotique", "signalement")
        if any(k in text for k in critical):
            return RiskLevel.CRITICAL
        if any(k in text for k in high):
            return RiskLevel.HIGH
        if any(k in text for k in medium):
            return RiskLevel.MEDIUM
        return RiskLevel.LOW

    @staticmethod
    def _risk_to_severity(risk: RiskLevel, domain: str) -> IntentSeverity:
        if risk == RiskLevel.CRITICAL or domain == "emergency":
            return IntentSeverity.EMERGENCY
        if risk == RiskLevel.HIGH:
            return IntentSeverity.URGENT
        if risk == RiskLevel.MEDIUM:
            return IntentSeverity.ELEVATED
        if domain in ("mapping", "traffic"):
            return IntentSeverity.ROUTINE
        return IntentSeverity.INFO

    @staticmethod
    def _needs_location(intent_type: str, text: str) -> bool:
        if intent_type in ("navigate", "medical_request", "report_emergency", "traffic_query"):
            return True
        return any(k in text for k in ("proche", "plus proche", "où", "itinéraire", "là-bas", "la-bas"))
