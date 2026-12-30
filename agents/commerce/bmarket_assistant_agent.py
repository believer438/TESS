"""Agent commerce B-Market pour les lectures et prévisualisations sûres."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any
import re

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.registry.tool_registry import InMemoryToolRegistry


_CAPABILITY_TO_TOOL = {
    "search_products": "search_product",
    "search_product": "search_product",
    "analyze_query": "analyze_query",
    "get_recommendations": "get_recommendations",
    "get_product": "get_product",
    "get_product_details": "get_product",
    "get_product_offers": "get_product_offers",
    "product_offers": "get_product_offers",
    "get_buy_box": "get_buy_box",
    "buy_box": "get_buy_box",
    "list_categories": "list_categories",
    "categories": "list_categories",
    "list_brands": "list_brands",
    "brands": "list_brands",
    "get_cart": "get_cart",
    "view_cart": "get_cart",
    "preview_price": "preview_price",
    "price_preview": "preview_price",
    "validate_coupon": "validate_coupon",
    "coupon_validate": "validate_coupon",
    "get_product_rating": "get_product_rating",
    "product_rating": "get_product_rating",
    "get_product_reviews": "get_product_reviews",
    "product_reviews": "get_product_reviews",
    "manual_payment_options": "manual_payment_options",
    "payment.get_manual_options": "manual_payment_options",
    "get_manual_payment": "get_manual_payment",
    "manual_payment_status": "get_manual_payment",
    "payment.get_manual_submission": "get_manual_payment",
}

_REQUIRED_INPUTS = {
    "get_product": ("product_id",),
    "get_product_offers": ("product_id",),
    "get_buy_box": ("product_id",),
    "preview_price": ("offer_id",),
    "validate_coupon": ("offer_id", "coupon_code"),
    "get_product_rating": ("product_id",),
    "get_product_reviews": ("product_id",),
    "get_manual_payment": ("submission_id",),
}


def _extract_id(text: str, prefixes: tuple[str, ...]) -> str | None:
    pattern = r"(?:" + "|".join(re.escape(prefix) for prefix in prefixes) + r")[A-Za-z0-9_-]+"
    match = re.search(pattern, text, flags=re.IGNORECASE)
    return match.group(0) if match else None


def _clean_search_query(text: str) -> str:
    """Réduit les mots de commande avant transmission au catalogue."""
    query = re.sub(
        r"\b(cherche|recherche|trouve|montre(?:-moi)?|donne-moi|s'il te plaît|stp)\b",
        " ", text, flags=re.IGNORECASE,
    )
    return " ".join(query.split()) or text.strip()


@dataclass
class BMarketAssistantAgent(BaseAgent):
    """Exécute uniquement des consultations B-Market allowlistées."""

    _tool_registry: InMemoryToolRegistry | None = field(default=None, init=False)
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, None)
        self._definition = AgentDefinition(
            id="bmarket-assistant-agent",
            name="B-Market Assistant Agent",
            domain="commerce",
            description="Assistant catalogue, offres, panier, prix et coupons B-Market.",
            permissions=["commerce:read"],
            tools=list(sorted(set(_CAPABILITY_TO_TOOL.values()))),
            scope=["commerce", "bmarket", "catalog", "cart", "pricing"],
            can=[
                "chercher des produits",
                "expliquer une fiche et comparer des offres",
                "consulter le panier courant",
                "prévisualiser un prix",
                "valider un coupon sans le consommer",
                "consulter la note et les avis vérifiés d'un produit",
                "expliquer et améliorer une recherche",
                "proposer des recommandations personnalisées",
            ],
            cannot=[
                "payer ou confirmer une commande",
                "modifier silencieusement le panier",
                "réserver ou consommer un coupon",
                "inventer un stock, un prix ou une permission",
            ],
            keywords=[
                "produit", "article", "cherche", "recherche", "trouve", "sac",
                "chaussure", "téléphone", "iphone", "offre", "prix", "panier",
                "coupon", "promo", "catégorie", "marque", "catalogue", "boutique",
                "note", "avis", "étoile", "rating", "reviews",
            ],
        )

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    def bind_tool_registry(self, registry: InMemoryToolRegistry) -> None:
        self._tool_registry = registry

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        if self._tool_registry is None:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="ToolRegistry B-Market non configuré.",
                output={"configuration_error": "tool_registry_unavailable"},
            )

        capability = str(input.context.get("capability") or "search_products")
        tool_id = _CAPABILITY_TO_TOOL.get(capability, capability)
        available_tool_ids = {tool.tool_id for tool in self._tool_registry.list_for_agent(self.definition.id)}
        if tool_id not in available_tool_ids:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="Capacité B-Market non autorisée ou non exposée.",
                output={"error_type": "TOOL_NOT_ALLOWED", "capability": capability},
            )

        params = dict(input.context.get("tool_params") or {})
        # Une seule forme d'entrée, adaptée à l'outil sélectionné. Cela évite
        # d'envoyer un ``query`` inutile à chaque endpoint.
        if tool_id in {"search_product", "analyze_query"}:
            params.setdefault("query", input.context.get("query") or _clean_search_query(input.intent))
        if input.context.get("_authorization"):
            params["_authorization"] = input.context["_authorization"]
        for key in (
            "product_id", "offer_id", "coupon_code", "quantity", "currency",
            "country_code", "region_code", "limit", "submission_id",
        ):
            if key in input.context and key not in params:
                params[key] = input.context[key]
        params = {key: value for key, value in params.items() if value is not None}

        if tool_id in {"get_product", "get_product_offers", "get_buy_box"}:
            params.setdefault(
                "product_id",
                _extract_id(input.intent, ("prod_", "product_", "product-")),
            )
        elif tool_id == "preview_price":
            params.setdefault(
                "offer_id",
                _extract_id(input.intent, ("offer_", "offer-")),
            )
        elif tool_id == "validate_coupon":
            params.setdefault(
                "offer_id",
                _extract_id(input.intent, ("offer_", "offer-")),
            )
            if not params.get("coupon_code"):
                coupon_match = re.search(r"\b[A-Z0-9][A-Z0-9_-]{3,}\b", input.intent.upper())
                if coupon_match and coupon_match.group(0) not in {"COUPON", "PROMO"}:
                    params["coupon_code"] = coupon_match.group(0)
        elif tool_id in {"get_product_rating", "get_product_reviews"}:
            params.setdefault("product_id", _extract_id(input.intent, ("prod_", "product_", "product-")))
        elif tool_id == "get_manual_payment":
            params.setdefault("submission_id", _extract_id(input.intent, ("man_", "manual_", "submission_", "submission-")))
        params = {key: value for key, value in params.items() if value is not None}

        missing = [key for key in _REQUIRED_INPUTS.get(tool_id, ()) if not params.get(key)]
        if missing:
            field = missing[0]
            questions = {
                "product_id": "Quel est l’identifiant du produit à consulter ?",
                "offer_id": "Quel est l’identifiant de l’offre concernée ?",
                "coupon_code": "Quel est le code coupon à vérifier ?",
                "submission_id": "Quel est l’identifiant de la demande de paiement ?",
            }
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="WAITING_USER",
                message=questions[field],
                output={
                    "waiting_for_user": True,
                    "missing_fields": missing,
                    "next_question": questions[field],
                    "tool_id": tool_id,
                },
            )

        try:
            execute_async = getattr(self._tool_registry, "execute_async", None)
            execute_args = (
                tool_id,
                str(input.context.get("user_id", "system")),
                params,
            )
            execute_kwargs = {
                "agent_id": self.definition.id,
                "permissions": list(
                    input.context.get("user_permissions", input.context.get("permissions", []))
                ),
            }
            if callable(execute_async):
                result = await execute_async(
                    *execute_args,
                    **execute_kwargs,
                    execution_context={
                        key: input.context[key]
                        for key in ("mission_id", "task_id")
                        if input.context.get(key) is not None
                    }
                    | {"correlation_id": input.correlation_id},
                )
            else:
                result = await asyncio.to_thread(
                    self._tool_registry.execute,
                    *execute_args,
                    **execute_kwargs,
                )
        except (KeyError, PermissionError, ValueError) as exc:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message=f"Outil B-Market refusé ou indisponible: {exc}",
                output={"error_type": type(exc).__name__, "tool_id": tool_id},
            )

        # A connector result is authoritative.  A mock fixture, an
        # unverified result, or a failed provider is never a completed B-Market
        # operation and must not be turned into a successful agent response.
        result_status = str(result.get("status", "")).upper()
        if (
            result_status != "SUCCESS"
            or result.get("verified") is not True
            or result.get("mode") in {"MOCK", "SIMULATED"}
        ):
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="B-Market réel indisponible : aucune donnée vérifiée n’a été récupérée.",
                output={
                    "provider_state": "UNAVAILABLE",
                    "executed": False,
                    "tool_id": tool_id,
                    "result": result,
                },
            )

        return AgentHandleResult(
            agent_id=self.definition.id,
            status="COMPLETED",
            message="Données B-Market vérifiées récupérées.",
            output={"tool_id": tool_id, "capability": capability, "result": result},
        )


bmarket_assistant_agent = BMarketAssistantAgent()
