"""Helpers de présentation sans gabarit de réponse conversationnelle."""

import re
from typing import Any


def compose_reply(**_: Any) -> str:
    """Compatibilité legacy sans phrase de remplacement codée en dur."""
    return ""


def compact_user_reply(text: str, *, max_chars: int = 260) -> str:
    """Rend une réponse affichable courte sans changer son sens."""
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    clean = clean.replace("**", "").replace("`", "")
    if len(clean) <= max_chars:
        return clean
    clipped = clean[: max_chars - 1].rsplit(" ", 1)[0].rstrip(" ,;:")
    return f"{clipped}…"


__all__ = [
    "compose_reply",
    "compact_user_reply",
]
