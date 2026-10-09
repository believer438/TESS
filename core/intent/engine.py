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

    DOMAIN_AGENTS: dict[str, list[str]] = {
        # Fallback legacy uniquement lorsque l'engine est créé sans registre.
        # Avec le registre actif, _build_domain_agents() est l'autorité et
        # renvoie exclusivement les quatre agents canoniques.
        "emergency": ["fire-agent", "emergency-agent", "location-agent"],
        "medical": ["medical-agent", "location-agent", "emergency-agent"],
        "traffic": ["traffic-agent", "location-agent", "mapping-agent"],
        "legal": ["legal-agent", "security-agent", "audit-agent"],
        "mapping": ["location-agent", "mapping-agent", "traffic-agent"],
        "local_knowledge": ["local-knowledge-agent"],
        "home": ["home-agent", "security-agent"],
        "banking": ["banking-agent", "security-agent", "audit-agent"],
        "commerce": ["commerce-orchestrator"],
        "followups": ["follow-up-agent"],
        "reminders": ["reminder-agent"],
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
        # Une action explicite doit primer sur un nom de ville fourni comme
        # précision (« appelle la police — RDC, Goma »).
        "call_contact": ("appelle", "appeler", "téléphone", "telephone"),
        "local_place_query": (
            "goma", "katindo", "himbi", "nyiragongo", "grand marché",
            "marché central", "hôpital général", "hopital general",
        ),
        "find_place": ("trouve", "cherche", "où", "ou est"),
        "follow_up_create": ("préviens-moi quand", "préviens moi quand", "suis cette tâche", "tiens-moi au courant", "suivi", "follow-up"),
        "reminder_create": ("rappelle-moi", "rappelle moi", "souviens-moi", "souviens moi", "reminder", "rappel"),
    }

    def __init__(self, workflows_dir: Path | None = None, agent_registry: object | None = None) -> None:
        root = Path(__file__).resolve().parents[2]
        self.workflows_dir = workflows_dir or (root / "workflows")
        self.agent_registry = agent_registry
        self._registry_backed = agent_registry is not None
        self.domain_agents = self._build_domain_agents(agent_registry)
        self._triggers = self._load_triggers()

    def _build_domain_agents(self, agent_registry: object | None) -> dict[str, list[str]]:
        """Construit le routage depuis le registre actif.

        ``DOMAIN_AGENTS`` reste uniquement un fallback de compatibilité pour
        les tests ou les intégrations qui créent IntentEngine sans bootstrap.
        En production, le registre démarré est la source de vérité.
        """
        if agent_registry is None:
            return {domain: list(agent_ids) for domain, agent_ids in self.DOMAIN_AGENTS.items()}
        list_definitions = getattr(agent_registry, "list_definitions", None)
        if not callable(list_definitions):
            return {domain: list(agent_ids) for domain, agent_ids in self.DOMAIN_AGENTS.items()}
        dynamic: dict[str, list[str]] = {}
        for definition in list_definitions():
            agent_id = str(getattr(definition, "agent_id", ""))
            for domain in getattr(definition, "supported_domains", []) or []:
                dynamic.setdefault(str(domain), []).append(agent_id)
        # With a live registry, absence means absence. Do not reintroduce a
        # generic supervisor as an executable business agent: the supervisor
        # monitors execution, while capability discovery must remain honest.
        return {domain: list(dict.fromkeys(agent_ids)) for domain, agent_ids in dynamic.items()}

    def _load_triggers(self) -> list[WorkflowTrigger]:
        triggers: list[WorkflowTrigger] = []
        # Les workflows déclarés dans ``workflows/`` sont découverts sans
        # modifier le Core à chaque ajout d'un scénario plug-and-play.
        for path in sorted(self.workflows_dir.glob("*.yaml")):
            with path.open(encoding="utf-8") as f:
                data = yaml.safe_load(f)
            if not isinstance(data, dict) or not data.get("id"):
                continue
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
        # Avec un registre actif, ce moteur ne possède pas l'autorité
        # sémantique. Le classifieur LLM reçoit le message et l'état runtime;
        # ce composant ne doit pas transformer une formulation nouvelle en
        # intention connue via INTENT_TYPES ou les workflows lexicaux.
        # L'ancien moteur reste disponible uniquement pour les intégrations
        # legacy qui l'instancient explicitement sans registre.
        if self._registry_backed:
            return self._neutral_result(text, resolved_text=resolved_text)

        source = (resolved_text or text).lower()
        raw_lower = text.lower()

        intent_type = self._detect_intent_type(source)
        # Les repères connus de Goma doivent être traités par la connaissance
        # locale avant le workflow navigation, dont le mot générique « où »
        # pourrait sinon détourner la requête vers un geocode externe.
        workflow_match = (
            None
            if intent_type in {"general_query", "local_place_query"}
            else self._match_workflow(source)
        )
        # Un mot ressemblant à une capacité n'est pas une intention. Par
        # exemple, « les avions volent » ne demande pas une mission drone et
        # « tout roule chez toi ? » ne demande pas le trafic routier. Le
        # registre des agents décrit les capacités disponibles ; seul le LLM
        # peut décider qu'une demande générale devient opérationnelle.
        domain = workflow_match.domain if workflow_match else self._infer_domain(intent_type)
        risk = workflow_match.risk_level if workflow_match else self._infer_risk(source)
        severity = self._risk_to_severity(risk, domain)
        default_agents = [] if self._registry_backed else ["supervisor-agent"]
        agents = (
            list(workflow_match.agents)
            if workflow_match
            else ([] if intent_type == "general_query" else self.domain_agents.get(domain, default_agents))
        )
        location_required = self._needs_location(intent_type, source)
        requires_confirmation = risk in (RiskLevel.HIGH, RiskLevel.CRITICAL) or intent_type in (
            "banking_query",
            "home_control",
            "call_contact",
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
            action_requested=intent_type != "general_query",
            requested_action=None if intent_type == "general_query" else intent_type,
            missing_information=["location"] if location_required else [],
            location_required=location_required,
            required_agents=agents,
            suggested_workflow=workflow_match.workflow_id if workflow_match else None,
            metadata={
                "resolved_text": resolved_text,
                "priority": workflow_match.priority if workflow_match else "P4",
            },
        )

    @staticmethod
    def _neutral_result(text: str, *, resolved_text: str | None = None) -> IntentResult:
        """Enveloppe neutre remise au véritable classifieur cognitif."""
        return IntentResult(
            intent_id=f"int_{uuid.uuid4().hex[:12]}",
            raw_text=text,
            intent_type="general_query",
            classified_domain="general",
            confidence=0.0,
            risk_level=RiskLevel.LOW,
            severity=IntentSeverity.INFO,
            requires_confirmation=False,
            action_requested=False,
            requested_action=None,
            missing_information=[],
            location_required=False,
            required_agents=[],
            suggested_workflow=None,
            metadata={
                "resolved_text": resolved_text,
                "semantic_classification_deferred": True,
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
            "local_place_query": "local_knowledge",
            "call_contact": "communication",
            "follow_up_create": "followups",
            "reminder_create": "reminders",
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
