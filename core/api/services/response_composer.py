"""Fail-safe technique quand le cerveau LLM ne peut pas formuler la réponse.

Ce module ne compose volontairement plus de réponses métier. Toute
communication contextualisée appartient au DialogueLLMAgent ; ce point de
compatibilité ne peut retourner qu'un état technique contrôlé.
"""

from typing import Any


LLM_UNAVAILABLE_MESSAGE = (
    "TESS est temporairement indisponible : je n’ai pas pu préparer une "
    "réponse fiable. Aucune action externe n’a été exécutée ; réessaie dans "
    "quelques instants."
)


def compose_offline_conversation_reply(user_text: str | None = None) -> str:
    """Retourne uniquement le message technique autorisé en mode dégradé."""
    return LLM_UNAVAILABLE_MESSAGE


def compose_reply(**_: Any) -> str:
    """Compatibilité legacy : ne génère jamais de réponse métier codée."""
    return LLM_UNAVAILABLE_MESSAGE


__all__ = [
    "LLM_UNAVAILABLE_MESSAGE",
    "compose_offline_conversation_reply",
    "compose_reply",
]
