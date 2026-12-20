"""Profils de traitement des conversations."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def conversation_profile(context: Mapping[str, Any] | None) -> str:
    """Normalise les noms publics et les anciens indicateurs de mode."""
    context = context or {}
    mode = str(context.get("mode") or "assistant").strip().casefold()
    if mode in {"search", "research", "recherche"}:
        return "search"
    if mode in {"reflect", "reason", "réfléchir", "reflechir"} or (
        context.get("analysis_mode") or context.get("long_thinking")
    ):
        return "reflect"
    return "normal"
