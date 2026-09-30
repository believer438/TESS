"""Sélection locale et déterministe des outils pertinents.

Cette couche ne sollicite aucun LLM. Elle filtre d'abord par agent et
permissions, puis classe les outils avec une petite table de mots-clés. Le
modèle ne reçoit donc jamais 200 descriptions lorsqu'un seul outil suffit.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from core.registry.tool_registry import InMemoryToolRegistry
from core.types.common import ToolDefinition


@dataclass(frozen=True)
class ToolCandidate:
    tool: ToolDefinition
    score: int
    matched_keywords: tuple[str, ...] = ()


_KEYWORDS: dict[str, tuple[str, ...]] = {
    "search_product": ("cherche", "recherche", "trouve", "produit", "article", "catalogue"),
    "analyze_query": ("corrige", "requête", "query", "suggestion", "autocomplete", "catégorie"),
    "get_recommendations": ("recommande", "recommandation", "pour moi", "similaire", "suggestion", "aimeriez"),
    "get_product": ("fiche", "détails", "detail", "produit"),
    "get_product_offers": ("offre", "vendeur", "compare", "comparer"),
    "get_buy_box": ("meilleure offre", "buy box", "meilleur vendeur"),
    "list_categories": ("catégorie", "categories", "taxonomie"),
    "list_brands": ("marque", "brands"),
    "get_cart": ("panier", "mon panier"),
    "preview_price": ("prix final", "calcul prix", "aperçu prix", "preview price"),
    "validate_coupon": ("coupon", "promo", "code promo", "code de réduction"),
    "get_product_rating": ("note", "étoile", "rating", "score"),
    "get_product_reviews": ("avis", "review", "reviews", "commentaires"),
}


def _tokens(text: str) -> set[str]:
    return {token for token in re.findall(r"[\wÀ-ÿ-]+", text.lower()) if len(token) > 2}


class ToolDiscovery:
    """Retourne uniquement les outils autorisés et plausibles pour une demande."""

    def __init__(self, registry: InMemoryToolRegistry) -> None:
        self.registry = registry

    def discover(
        self,
        agent_id: str,
        text: str,
        permissions: list[str] | None = None,
        *,
        limit: int = 3,
    ) -> list[ToolCandidate]:
        granted = set(permissions or [])
        request_tokens = _tokens(text)
        candidates: list[ToolCandidate] = []
        for tool in self.registry.list_for_agent(agent_id):
            if granted and "*" not in granted and not any(
                permission in granted
                or f"{permission.split(':')[0]}:*" in granted
                or "admin:*" in granted
                for permission in tool.permissions
            ):
                continue
            words = set(tool.keywords) | set(_KEYWORDS.get(tool.tool_id, ()))
            matched = tuple(sorted(request_tokens.intersection({w.lower() for w in words})))
            score = len(matched) * 10
            if score:
                candidates.append(ToolCandidate(tool, score, matched))
        candidates.sort(key=lambda candidate: (-candidate.score, candidate.tool.tool_id))
        return candidates[:limit]

    def select_one(
        self, agent_id: str, text: str, permissions: list[str] | None = None
    ) -> ToolCandidate | None:
        candidates = self.discover(agent_id, text, permissions, limit=1)
        return candidates[0] if candidates else None
