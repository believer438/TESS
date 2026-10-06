"""Prétraitement déterministe avant tout routeur ou modèle."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class InputProfile:
    input_type: str
    language: str
    characters: int
    estimated_tokens: int
    has_attachment: bool
    complexity: str
    priority: str
    requires_history_hint: bool

    def as_dict(self) -> dict[str, object]:
        return {
            "input_type": self.input_type,
            "language": self.language,
            "characters": self.characters,
            "estimated_tokens": self.estimated_tokens,
            "has_attachment": self.has_attachment,
            "complexity": self.complexity,
            "priority": self.priority,
            "requires_history_hint": self.requires_history_hint,
        }


def preprocess_text(text: str, *, has_attachment: bool = False) -> InputProfile:
    normalized = " ".join(text.split())
    characters = len(text)
    estimated_tokens = max(1, (characters + 3) // 4) if characters else 0
    words = len(normalized.split())
    sensitive = any(
        marker in normalized.casefold()
        for marker in ("danger", "urgence", "couteau", "arme", "violence", "me frappe")
    )
    complex_markers = (
        "analyse", "compare", "résume", "resume", "planifie", "explique",
        "document", "plusieurs", "détaille", "detaille",
    )
    if sensitive:
        complexity, priority = "high", "high"
    elif characters > 6000 or words > 1000:
        complexity, priority = "high", "normal"
    elif characters > 1200 or any(marker in normalized.casefold() for marker in complex_markers):
        complexity, priority = "medium", "normal"
    else:
        complexity, priority = "low", "normal"
    history_hint = any(
        marker in normalized.casefold()
        for marker in ("rappelle", "historique", "notre conversation", "ce sujet", "résume", "resume")
    )
    return InputProfile(
        input_type="document" if has_attachment else "text",
        language=_guess_language(normalized),
        characters=characters,
        estimated_tokens=estimated_tokens,
        has_attachment=has_attachment,
        complexity=complexity,
        priority=priority,
        requires_history_hint=history_hint,
    )


def is_casual_conversation(text: str) -> bool:
    """Return whether the bounded no-action Fast Path may be used.

    This is deliberately a routing guard, not an answer generator. Messages
    outside this small contract continue through the LLM and orchestrator.
    """
    normalized = re.sub(r"[^a-zàâçéèêëîïôûùüÿñæœ'\s?]", " ", text.lower())
    normalized = re.sub(r"\s+", " ", normalized).strip()
    normalized = re.sub(r"\b(?:tess|assistant)\b", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return bool(re.fullmatch(
        r"(?:salut|bonjour|bonsoir|hello|coucou|hey|yo|wesh|comment ça va|"
        r"comment ca va|ça va|ca va|comment vas[- ]tu|comment tu vas|"
        r"comment vous allez|comment allez[- ]vous|tu vas bien|vous allez bien|"
        r"qui es[- ]tu|c'est quoi ton problème(?: toi)?|c est quoi ton probleme(?: toi)?|"
        r"ce quoi ton problème(?: toi)?|ce quoi ton probleme(?: toi)?)"
        r"(?:[\s,]+(?:salut|bonjour|bonsoir|hello|coucou|hey|yo|wesh|comment ça va|"
        r"comment ca va|ça va|ca va|comment vas[- ]tu|comment tu vas|"
        r"comment vous allez|comment allez[- ]vous|tu vas bien|vous allez bien|"
        r"qui es[- ]tu|c'est quoi ton problème(?: toi)?|c est quoi ton probleme(?: toi)?|"
        r"ce quoi ton problème(?: toi)?|ce quoi ton probleme(?: toi)?))*\s*[?!.]*",
        normalized,
    ))


def _guess_language(text: str) -> str:
    if not text:
        return "unknown"
    if re.search(r"\b(le|la|les|une|des|est|bonjour|avec|pour)\b", text.casefold()):
        return "fr"
    if re.search(r"\b(the|and|you|with|for|hello)\b", text.casefold()):
        return "en"
    return "unknown"


__all__ = ["InputProfile", "is_casual_conversation", "preprocess_text"]
