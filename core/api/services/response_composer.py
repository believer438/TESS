"""Fail-safe technique quand le cerveau LLM ne peut pas formuler la réponse.

Ce module ne compose volontairement plus de réponses métier. Toute
communication contextualisée appartient au DialogueLLMAgent ; ce point de
compatibilité ne peut retourner qu'un état technique contrôlé.
"""

import re
from typing import Any


LLM_UNAVAILABLE_MESSAGE = (
    "Je n’ai pas pu préparer une réponse fiable. Aucune action externe n’a été exécutée."
)


def compose_offline_conversation_reply(user_text: str | None = None) -> str:
    """Réponse locale courte pour garder le dialogue utilisable sans LLM.

    Cette voie ne traite aucune demande métier et ne confirme aucune action;
    elle sert seulement les échanges conversationnels à faible risque.
    """
    text = " ".join((user_text or "").casefold().split())
    if any(marker in text for marker in ("bonjour", "salut", "bonsoir", "coucou", "hello")):
        return "Bonjour ! Je suis TESS. Comment puis-je vous aider ?"
    if any(marker in text for marker in ("qui es-tu", "qui es tu", "présente-toi", "presente toi")):
        return "Je suis TESS, votre assistante. Je peux vous aider à comprendre, orienter et suivre vos demandes."
    if any(marker in text for marker in ("merci", "super", "d'accord", "d’accord")):
        return "Avec plaisir ! Je vous écoute."
    return "Je vous écoute. Que souhaitez-vous faire ?"


def compose_reply(**_: Any) -> str:
    """Compatibilité legacy : ne génère jamais de réponse métier codée."""
    return LLM_UNAVAILABLE_MESSAGE


def compact_user_reply(text: str, *, max_chars: int = 260) -> str:
    """Rend une réponse affichable courte sans changer son sens."""
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    clean = clean.replace("**", "").replace("`", "")
    if len(clean) <= max_chars:
        return clean
    clipped = clean[: max_chars - 1].rsplit(" ", 1)[0].rstrip(" ,;:")
    return f"{clipped}…"


__all__ = [
    "LLM_UNAVAILABLE_MESSAGE",
    "compose_offline_conversation_reply",
    "compose_reply",
    "compact_user_reply",
]
