"""Réponses conversationnelles déterministes, honnêtes et lisibles."""

from __future__ import annotations

from typing import Any


def compose_reply(
    *,
    domain: str,
    risk: str,
    mission_id: str | None,
    status: str,
    allowed: bool,
    reason: str,
    requires_confirmation: bool,
    agents: list[str],
    tasks_executed: int,
    waiting_for_user: str | None = None,
    products: list[dict[str, Any]] | None = None,
) -> str:
    """Compose sans inventer un envoi externe ni masquer une décision policy."""
    if not allowed:
        return f"Je préfère m'arrêter ici : {reason or 'cette demande n’est pas autorisée par la politique TESS'}."

    if waiting_for_user:
        return f"J’ai besoin d’une précision avant de continuer : {waiting_for_user}"

    if requires_confirmation:
        opening = (
            "Je comprends la demande. J’ai préparé la suite, mais je te demande "
            "une confirmation explicite avant toute action sensible."
        )
    elif risk == "CRITICAL" and domain in {"emergency", "medical"}:
        opening = "Je comprends l’urgence et je garde chaque étape traçable."
    else:
        opening = "D’accord, je m’en occupe."

    details: list[str] = []
    if mission_id:
        details.append(f"Mission {mission_id} : {status.lower()}.")
    if agents:
        details.append("J’ai mobilisé " + ", ".join(agents) + ".")
    if tasks_executed and not requires_confirmation:
        details.append(f"{tasks_executed} étape(s) ont été traitées par TESS.")
    if products:
        labels = [str(p.get("name") or p.get("title") or p.get("product_id")) for p in products[:5]]
        details.append("J’ai trouvé : " + "; ".join(labels) + ".")
    if not details:
        details.append("Je n’ai déclenché aucune action externe non confirmée.")
    return " ".join([opening, *details])


__all__ = ["compose_reply"]
