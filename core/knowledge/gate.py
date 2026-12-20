"""Grounding gate for factual and technical dialogue.

The gate does not answer a question and never invents evidence. It only
decides whether the dialogue model has authoritative material to use. The
orchestrator remains responsible for retrieval and tool execution.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from core.intelligence.preprocessor import is_casual_conversation


_GROUNDING_MARKERS = (
    "quel modèle", "quel modele", "quelle version", "quel port", "endpoint",
    "api", "configuration", "configuré", "configure", "actuellement",
    "déployé", "deploye", "architecture", "base de données", "database",
    "postgres", "supabase", "redis", "openrouter", "agent", "outil",
    "workflow", "capacité", "capacite",
    "base de connaissances", "connaissances internes", "documentation interne",
    "capacités documentées", "capacites documentees",
    # Une question détaillée sur TESS est une demande de connaissance, même
    # si elle n'emploie pas les mots « architecture » ou « documentation ».
    # Elle doit donc traverser le RAG avant toute réponse conversationnelle.
    "sur toi", "sur t.e.s.s.", "à propos de toi", "a propos de toi",
    "plus de détails", "plus de details", "en détail", "en detail",
    "détaille", "detaille", "qu'est-ce que tess", "qu est ce que tess",
    "est-ce que .* existe", "est ce que .* existe", "qui es-tu", "qui es tu",
    "ton créateur", "ton createur", "ta mission", "tes limites",
)

_TOPIC_LABELS = (
    ("modèle", ("modèle", "modele", "provider", "openrouter")),
    ("configuration/runtime", ("version", "port", "endpoint", "configuration", "configuré", "deploy", "actuellement")),
    ("architecture", ("architecture", "base de données", "database", "postgres", "supabase", "redis")),
    ("agents et outils", ("agent", "outil", "workflow", "capacité", "capacite")),
    ("identité de T.E.S.S.", (
        "qui es-tu", "qui es tu", "créateur", "createur", "mission", "limites",
        "définition", "definition", "responsabilités", "responsabilites",
        "sur toi", "sur t.e.s.s.", "à propos de toi", "a propos de toi",
        "plus de détails", "plus de details", "en détail", "en detail",
        "détaille", "detaille", "qu'est-ce que tess", "qu est ce que tess",
    )),
)

_TOPIC_CATEGORIES = {
    "modèle": {"model", "provider", "ai", "runtime"},
    "configuration/runtime": {"runtime", "configuration", "deployment"},
    "architecture": {"architecture", "database", "integration"},
    "agents et outils": {"agent", "tool", "workflow", "capability"},
    "identité de T.E.S.S.": {"identity", "mission", "safety"},
}


@dataclass(frozen=True, slots=True)
class KnowledgeGateResult:
    requires_grounding: bool
    has_authoritative_evidence: bool
    must_admit_unknown: bool
    missing_topics: tuple[str, ...] = field(default_factory=tuple)
    evidence_ids: tuple[str, ...] = field(default_factory=tuple)

    def as_context(self) -> dict[str, Any]:
        return {
            "requires_grounding": self.requires_grounding,
            "has_authoritative_evidence": self.has_authoritative_evidence,
            "must_admit_unknown": self.must_admit_unknown,
            "missing_topics": list(self.missing_topics),
            "evidence_ids": list(self.evidence_ids),
        }


def requires_grounding(text: str) -> bool:
    """Return whether the message asks for TESS-owned technical knowledge."""
    normalized = " ".join(text.casefold().split())
    if not normalized:
        return False
    # L'identité conversationnelle et les formules de politesse sont traitées
    # par le modèle de dialogue. Elles ne doivent jamais déclencher une
    # recherche documentaire ni une réponse brute issue de la base.
    if is_casual_conversation(normalized):
        return False
    if normalized.startswith(("qui es-tu", "qui es tu")):
        return False
    for marker in _GROUNDING_MARKERS:
        if " .* " in marker:
            continue
        if re.search(rf"(?<!\w){re.escape(marker)}(?!\w)", normalized):
            return True
    return (
        normalized.startswith(("est-ce que", "est ce que"))
        and " existe" in normalized
    )


def assess_grounding(
    text: str,
    relevant_memory: list[dict[str, Any]] | None,
    *,
    semantic_need: str | None = None,
) -> KnowledgeGateResult:
    """Assess only provenance, never semantic truth from the LLM itself."""
    semantic_need = str(semantic_need or "none").casefold()
    if not requires_grounding(text) and semantic_need not in {"knowledge", "capability"}:
        return KnowledgeGateResult(False, False, False)
    normalized = text.casefold()
    requested_topics = tuple(
        label
        for label, markers in _TOPIC_LABELS
        if any(marker in normalized for marker in markers)
    )
    if not requested_topics and semantic_need in {"knowledge", "capability"}:
        requested_topics = ("identité de T.E.S.S.",)
    elif not requested_topics:
        requested_topics = ("cette information technique",)

    evidence_ids: list[str] = []
    for item in relevant_memory or []:
        metadata = item.get("metadata") if isinstance(item, dict) else None
        if not isinstance(metadata, dict):
            continue
        if metadata.get("verification_status") != "verified":
            continue
        if metadata.get("knowledge_status", "active") != "active":
            continue
        source_type = str(metadata.get("source_type", "")).casefold()
        category = str(metadata.get("category", "")).casefold()
        knowledge_id = str(metadata.get("knowledge_id", "")).casefold()
        content = str(item.get("content", item.get("text", ""))).casefold()
        evidence_is_relevant = source_type == "runtime_authoritative"
        if not evidence_is_relevant:
            for topic in requested_topics:
                topic_tokens = _TOPIC_CATEGORIES.get(topic, set())
                if topic == "identité de T.E.S.S.":
                    topic_tokens = {"identity", "self_knowledge", "mission", "architecture", "capabilities"}
                if category in topic_tokens or any(token in knowledge_id for token in topic_tokens):
                    evidence_is_relevant = True
                    break
                query_tokens = [token for token in re.findall(r"[\wÀ-ÿ]+", normalized) if len(token) >= 5]
                if query_tokens and sum(token in content for token in query_tokens) >= 2:
                    evidence_is_relevant = True
                    break
        if not evidence_is_relevant:
            continue
        evidence_id = metadata.get("knowledge_id") or item.get("id")
        if evidence_id:
            evidence_ids.append(str(evidence_id))
    has_evidence = bool(evidence_ids)
    return KnowledgeGateResult(
        requires_grounding=True,
        has_authoritative_evidence=has_evidence,
        must_admit_unknown=not has_evidence,
        missing_topics=requested_topics,
        evidence_ids=tuple(dict.fromkeys(evidence_ids)),
    )


def safe_unknown_answer(result: KnowledgeGateResult) -> str:
    """Produce a deterministic non-hallucinatory answer for a knowledge gap."""
    topics = ", ".join(result.missing_topics)
    return (
        f"Je ne peux pas confirmer {topics} avec les sources et outils disponibles. "
        "Je préfère ne pas l'inventer. L'orchestrateur doit d'abord vérifier "
        "cette information ou signaler qu'elle reste inconnue."
    )


def assess_research_grounding(relevant_memory: list[dict[str, Any]] | None) -> KnowledgeGateResult:
    """Identify cited, current sources returned by an explicit research request."""
    ids: list[str] = []
    for item in relevant_memory or []:
        metadata = item.get("metadata") if isinstance(item, dict) else None
        if not isinstance(metadata, dict):
            continue
        if metadata.get("verification_status") != "verified":
            continue
        if metadata.get("knowledge_status", "active") != "active":
            continue
        source = metadata.get("citation") or metadata.get("source")
        identifier = metadata.get("knowledge_id") or metadata.get("source_id") or item.get("id")
        if source and identifier:
            ids.append(str(identifier))
    return KnowledgeGateResult(
        requires_grounding=True,
        has_authoritative_evidence=bool(ids),
        must_admit_unknown=not ids,
        missing_topics=() if ids else ("les sources demandées",),
        evidence_ids=tuple(dict.fromkeys(ids)),
    )


def research_sources(memory: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return unique references to the current, verified research evidence."""
    ids = assess_research_grounding(memory).evidence_ids
    sources: dict[str, dict[str, Any]] = {}
    for item in memory:
        metadata = item.get("metadata") if isinstance(item, dict) else None
        if not isinstance(metadata, dict):
            continue
        identifier = str(metadata.get("knowledge_id") or metadata.get("source_id") or item.get("id"))
        if identifier not in ids or identifier in sources:
            continue
        if metadata.get("verification_status") != "verified" or metadata.get("knowledge_status", "active") != "active":
            continue
        if not (metadata.get("citation") or metadata.get("source")):
            continue
        sources[identifier] = {
            "id": identifier,
            "citation": str(metadata.get("citation") or metadata.get("source")),
            "version": metadata.get("knowledge_version"),
            "updated_at": metadata.get("updated_at"),
        }
    return list(sources.values())[:5]


__all__ = [
    "KnowledgeGateResult",
    "assess_grounding",
    "assess_research_grounding",
    "research_sources",
    "requires_grounding",
    "safe_unknown_answer",
]
