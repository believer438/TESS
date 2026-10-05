"""Agent de recherche commerce réellement branché sur le registre de tools."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import AsyncEventBus
from core.registry.tool_registry import InMemoryToolRegistry
from core.integrations.connect import get_connect_service


@dataclass
class ProductSearchAgent(BaseAgent):
    """Recherche en lecture seule via ToolRegistry → ConnectService."""

    event_bus: AsyncEventBus | None = None
    _tool_registry: InMemoryToolRegistry | None = field(default=None, init=False)
    _definition: AgentDefinition = field(init=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self.event_bus)
        self._definition = AgentDefinition(
            id="product-search-agent",
            name="Product Search Agent",
            domain="commerce",
            description="Recherche et comparaison de produits en lecture seule.",
            permissions=["commerce:read"],
            tools=["search_product"],
            scope=["commerce", "products"],
            can=["rechercher un catalogue", "normaliser une requête", "retourner des résultats sourcés"],
            cannot=["acheter", "payer", "modifier une commande", "exposer des secrets"],
            risk_level="LOW",
            keywords=[
                "produit", "product", "acheter", "prix", "recherche", "cherche", "trouve",
                "catalogue", "offre", "disponibilité", "disponible", "comparer", "article",
                "sac", "chaussure", "téléphone", "iphone", "android", "ordinateur", "shopping",
                "panier",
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
                message="ToolRegistry commerce non configuré; aucune simulation autorisée.",
                output={"configuration_error": "tool_registry_unavailable"},
            )

        query = str(input.context.get("query") or input.context.get("text") or input.intent).strip()
        if not query or len(query) > 256:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="Requête produit vide ou trop longue.",
                output={"validation_error": "query_length"},
            )

        permissions = list(input.context.get("user_permissions", input.context.get("permissions", [])))
        try:
            # La recherche B-Market est une intégration serveur configurée par
            # l'opérateur. Elle ne demande pas une connexion OAuth distincte
            # par utilisateur, mais conserve le contrôle de permission du tool.
            user_id = str(input.context.get("user_id", "system"))
            service = get_connect_service().get_service(user_id, "ecommerce")
            if "commerce:read" not in permissions and "commerce:*" not in permissions and "admin:*" not in permissions and "*" not in permissions:
                return AgentHandleResult(
                    agent_id=self.definition.id,
                    status="REJECTED",
                    message="Permission commerce:read requise.",
                    output={"error_type": "PermissionError"},
                )
            if service is None or service.status.value != "Connected":
                return AgentHandleResult(
                    agent_id=self.definition.id,
                    status="REJECTED",
                    message="Catalogue commerce indisponible : aucun connecteur PRODUCTION connecté.",
                    output={
                        "status": "UNAVAILABLE",
                        "verified": False,
                        "available_for_real_execution": False,
                        "error_code": "ECOMMERCE_CONNECTOR_UNAVAILABLE",
                    },
                )
            raw = self._tool_registry.execute(
                "search_product",
                user_id,
                {"query": query},
                agent_id=self.definition.id,
                permissions=permissions,
            )
        except (KeyError, PermissionError, ValueError) as exc:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message=f"Recherche non autorisée ou indisponible: {exc}",
                output={"error_type": type(exc).__name__},
            )

        results = raw.get("data", {}).get("products", [])
        output: dict[str, Any] = {
            "query": query,
            "results": results,
            "source": raw.get("provider_id", "unknown"),
            "verified": bool(raw.get("verified", False)),
            "mode": raw.get("mode", "UNKNOWN"),
            "warning": raw.get("warning"),
        }
        await self.emit(
            "agent.commerce.product_search.completed",
            input.correlation_id,
            {"mission_id": input.mission_id, "query": query, "result_count": len(results)},
        )
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="COMPLETED",
            message=f"{len(results)} produit(s) trouvé(s).",
            output=output,
        )


product_search_agent = ProductSearchAgent()
