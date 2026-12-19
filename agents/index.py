"""
Registre central des agents Python TESS.

Usage (depuis T.E.S.S/) :
    PYTHONPATH=. python -c "from agents.index import register_all_agents; ..."
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agents.base import AgentPlugin, InMemoryAgentRegistry
from agents.ville import VILLE_AGENTS
from agents.education import EDUCATION_AGENTS
from agents.commerce import COMMERCE_AGENTS
from agents.maison import MAISON_AGENTS
from agents.finance import FINANCE_AGENTS
from agents.juridique import JURIDIQUE_AGENTS
from agents.communication import COMMUNICATION_AGENTS
from agents.mobile.plugin import mobile_agent
from agents.agriculture import AGRICULTURE_AGENTS
from agents.transport import TRANSPORT_AGENTS
from agents.government import GOVERNMENT_AGENTS
from agents.tourism import TOURISM_AGENTS
from agents.analytics import ANALYTICS_AGENTS
from agents.live import LIVE_AGENTS
from agents.edge import EDGE_AGENTS
from agents.drone import DRONE_AGENTS
from agents.platform import PLATFORM_AGENTS


@dataclass(frozen=True)
class ToolDefinition:
    tool_id: str
    name: str
    description: str
    agent_ids: list[str]
    permissions: list[str]
    risk_level: str
    confirmation_required: bool
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


# 36 agents domaine + 7 mini-orchestrateurs + mobile = 44 plugins
ALL_AGENTS: list[AgentPlugin] = [
    *VILLE_AGENTS,
    *EDUCATION_AGENTS,
    *COMMERCE_AGENTS,
    *MAISON_AGENTS,
    *FINANCE_AGENTS,
    *JURIDIQUE_AGENTS,
    *COMMUNICATION_AGENTS,
    *AGRICULTURE_AGENTS,
    *TRANSPORT_AGENTS,
    *GOVERNMENT_AGENTS,
    *TOURISM_AGENTS,
    *ANALYTICS_AGENTS,
    *LIVE_AGENTS,
    *EDGE_AGENTS,
    *DRONE_AGENTS,
    *PLATFORM_AGENTS,
    mobile_agent,
]

DEFAULT_TOOLS: list[ToolDefinition] = [
    ToolDefinition(
        tool_id="get_traffic_status",
        name="Traffic Status",
        description="État du trafic sur un segment routier",
        agent_ids=["traffic-agent"],
        permissions=["traffic:read"],
        risk_level="LOW",
        confirmation_required=False,
        input_schema={"type": "object", "properties": {"road_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"status": {"type": "string"}}},
    ),
    ToolDefinition(
        tool_id="weather_current",
        name="Weather Current",
        description="Météo actuelle pour une zone",
        agent_ids=["weather-agent"],
        permissions=["weather:read"],
        risk_level="LOW",
        confirmation_required=False,
        input_schema={"type": "object", "properties": {"location": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"temp_c": {"type": "number"}}},
    ),
    ToolDefinition(
        tool_id="geocode",
        name="Geocode",
        description="Géocodage d'une adresse ou alias local",
        agent_ids=["mapping-agent", "local-knowledge-agent"],
        permissions=["mapping:read"],
        risk_level="LOW",
        confirmation_required=False,
        input_schema={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
        output_schema={"type": "object", "properties": {"lat": {"type": "number"}, "lon": {"type": "number"}}},
    ),
    ToolDefinition(
        tool_id="search_product",
        name="Search Product",
        description="Recherche produit dans le catalogue commerce",
        agent_ids=["bmarket-assistant-agent", "product-search-agent", "marketplace-agent"],
        permissions=["commerce:read"],
        risk_level="LOW",
        confirmation_required=False,
        input_schema={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
        output_schema={"type": "object", "properties": {"results": {"type": "array"}}},
    ),
    ToolDefinition(
        tool_id="analyze_query", name="Analyze Search Query",
        description="Analyse une requête B-Market : correction, intention, entités et catégorie",
        agent_ids=["bmarket-assistant-agent", "product-search-agent"], permissions=["commerce:read"],
        risk_level="LOW", confirmation_required=False,
        input_schema={"type": "object", "required": ["query"]}, output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="get_recommendations", name="Get Recommendations",
        description="Récupère les recommandations personnalisées B-Market pour l'accueil",
        agent_ids=["bmarket-assistant-agent"], permissions=["commerce:read"],
        risk_level="LOW", confirmation_required=False,
        input_schema={"type": "object", "properties": {"limit": {"type": "integer"}}}, output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="get_product", name="Get Product Details",
        description="Consulte une fiche publique B-Market vérifiée",
        agent_ids=["bmarket-assistant-agent"], permissions=["commerce:read"],
        risk_level="LOW", confirmation_required=False,
        input_schema={"type": "object", "required": ["product_id"]}, output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="get_product_offers", name="Get Product Offers",
        description="Compare les offres actives d'un produit",
        agent_ids=["bmarket-assistant-agent"], permissions=["commerce:read"],
        risk_level="LOW", confirmation_required=False,
        input_schema={"type": "object", "required": ["product_id"]}, output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="get_buy_box", name="Get Buy Box",
        description="Consulte l'offre Buy Box éligible",
        agent_ids=["bmarket-assistant-agent"], permissions=["commerce:read"],
        risk_level="LOW", confirmation_required=False,
        input_schema={"type": "object", "required": ["product_id"]}, output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="list_categories", name="List Categories",
        description="Consulte les catégories publiques",
        agent_ids=["bmarket-assistant-agent"], permissions=["commerce:read"],
        risk_level="LOW", confirmation_required=False,
        input_schema={"type": "object"}, output_schema={"type": "array"},
    ),
    ToolDefinition(
        tool_id="list_brands", name="List Brands",
        description="Consulte les marques publiques actives",
        agent_ids=["bmarket-assistant-agent"], permissions=["commerce:read"],
        risk_level="LOW", confirmation_required=False,
        input_schema={"type": "object"}, output_schema={"type": "array"},
    ),
    ToolDefinition(
        tool_id="get_cart", name="Get Current Cart",
        description="Consulte le panier courant du client authentifié",
        agent_ids=["bmarket-assistant-agent"], permissions=["commerce:read"],
        risk_level="LOW", confirmation_required=False,
        input_schema={"type": "object"}, output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="preview_price", name="Preview Price",
        description="Calcule un aperçu de prix sans paiement ni verrouillage",
        agent_ids=["bmarket-assistant-agent"], permissions=["commerce:read"],
        risk_level="LOW", confirmation_required=False,
        input_schema={"type": "object", "required": ["offer_id"]}, output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="validate_coupon", name="Validate Coupon",
        description="Vérifie un coupon sans le réserver ni le consommer",
        agent_ids=["bmarket-assistant-agent"], permissions=["commerce:read"],
        risk_level="LOW", confirmation_required=False,
        input_schema={"type": "object", "required": ["offer_id", "coupon_code"]}, output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="get_product_rating", name="Get Product Rating",
        description="Consulte le score bayésien, Wilson et la distribution d'un produit",
        agent_ids=["bmarket-assistant-agent"], permissions=["commerce:read"],
        risk_level="LOW", confirmation_required=False,
        input_schema={"type": "object", "required": ["product_id"]}, output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="get_product_reviews", name="Get Product Reviews",
        description="Consulte les avis publiés et vérifiés d'un produit",
        agent_ids=["bmarket-assistant-agent"], permissions=["commerce:read"],
        risk_level="LOW", confirmation_required=False,
        input_schema={"type": "object", "required": ["product_id"]}, output_schema={"type": "array"},
    ),
    ToolDefinition(
        tool_id="prepare_order",
        name="Prepare Order",
        description="Prépare une commande (sans paiement)",
        agent_ids=["order-agent"],
        permissions=["commerce:order"],
        risk_level="HIGH",
        confirmation_required=True,
        input_schema={"type": "object", "properties": {"items": {"type": "array"}}},
        output_schema={"type": "object", "properties": {"order_ref": {"type": "string"}}},
    ),
    ToolDefinition(
        tool_id="check_balance",
        name="Check Balance",
        description="Consultation solde bancaire (mock)",
        agent_ids=["banking-agent"],
        permissions=["banking:read"],
        risk_level="MEDIUM",
        confirmation_required=False,
        input_schema={"type": "object", "properties": {"account_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"balance": {"type": "number"}}},
    ),
    ToolDefinition(
        tool_id="create_payment_request",
        name="Create Payment Request",
        description="Crée une demande de paiement (PolicyEngine)",
        agent_ids=["payment-agent"],
        permissions=["payment:request"],
        risk_level="CRITICAL",
        confirmation_required=True,
        input_schema={"type": "object", "properties": {"amount": {"type": "number"}, "currency": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"request_id": {"type": "string"}}},
    ),
    ToolDefinition(
        tool_id="control_device",
        name="Control Device",
        description="Contrôle un appareil domotique autorisé",
        agent_ids=["home-agent"],
        permissions=["home:control"],
        risk_level="MEDIUM",
        confirmation_required=True,
        input_schema={"type": "object", "properties": {"device_id": {"type": "string"}, "action": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"success": {"type": "boolean"}}},
    ),
    ToolDefinition(
        tool_id="device_registry_lookup",
        name="Device Registry Lookup",
        description="Consulte le registre d'appareils",
        agent_ids=["device-agent"],
        permissions=["device:read"],
        risk_level="LOW",
        confirmation_required=False,
        input_schema={"type": "object", "properties": {"device_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"device": {"type": "object"}}},
    ),
    ToolDefinition(
        tool_id="legal_guidance",
        name="Legal Guidance",
        description="Orientation juridique générale (RDC)",
        agent_ids=["legal-agent"],
        permissions=["legal:read"],
        risk_level="HIGH",
        confirmation_required=False,
        input_schema={"type": "object", "properties": {"topic": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"guidance": {"type": "string"}}},
    ),
    ToolDefinition(
        tool_id="report_abuse",
        name="Report Abuse",
        description="Prépare un signalement d'abus",
        agent_ids=["complaint-agent"],
        permissions=["complaint:file"],
        risk_level="HIGH",
        confirmation_required=True,
        input_schema={"type": "object", "properties": {"description": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"reference": {"type": "string"}}},
    ),
    ToolDefinition(
        tool_id="make_call",
        name="Make Call",
        description="Prépare un appel vocal supervisé",
        agent_ids=["call-agent"],
        permissions=["communication:call"],
        risk_level="HIGH",
        confirmation_required=True,
        input_schema={"type": "object", "properties": {"recipient": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"session_id": {"type": "string"}}},
    ),
    ToolDefinition(
        tool_id="send_sms",
        name="Send SMS",
        description="Prépare un envoi SMS",
        agent_ids=["messaging-agent"],
        permissions=["communication:send"],
        risk_level="HIGH",
        confirmation_required=True,
        input_schema={"type": "object", "properties": {"to": {"type": "string"}, "body": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"message_id": {"type": "string"}}},
    ),
    ToolDefinition(
        tool_id="translate_text",
        name="Translate Text",
        description="Traduction multilingue",
        agent_ids=["translation-agent"],
        permissions=["communication:translate"],
        risk_level="LOW",
        confirmation_required=False,
        input_schema={"type": "object", "properties": {"text": {"type": "string"}, "target_lang": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"translated": {"type": "string"}}},
    ),
    ToolDefinition(
        tool_id="push_notification",
        name="Push Notification",
        description="Envoie une notification push",
        agent_ids=["notification-agent"],
        permissions=["communication:notify"],
        risk_level="MEDIUM",
        confirmation_required=False,
        input_schema={"type": "object", "properties": {"title": {"type": "string"}, "body": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"notification_id": {"type": "string"}}},
    ),
    ToolDefinition(
        tool_id="follow_up.create",
        name="Create Follow-up",
        description="Crée un suivi corrélé à une mission ou une tâche",
        agent_ids=["follow-up-agent"],
        permissions=["followups:create"],
        risk_level="LOW",
        confirmation_required=False,
        input_schema={"type": "object", "properties": {"mission_id": {"type": "string"}, "task_id": {"type": "string"}, "description": {"type": "string"}}},
        output_schema={"type": "object"},
    ),
    ToolDefinition(
        tool_id="follow_up.list",
        name="List Follow-ups",
        description="Liste les suivis de l'utilisateur authentifié",
        agent_ids=["follow-up-agent"],
        permissions=["followups:read"],
        risk_level="LOW",
        confirmation_required=False,
        input_schema={"type": "object"},
        output_schema={"type": "array"},
    ),
    ToolDefinition(
        tool_id="follow_up.cancel",
        name="Cancel Follow-up",
        description="Annule un suivi en attente",
        agent_ids=["follow-up-agent"],
        permissions=["followups:manage"],
        risk_level="LOW",
        confirmation_required=False,
        input_schema={"type": "object", "required": ["follow_up_id"]},
        output_schema={"type": "object"},
    ),
]


def create_registry() -> InMemoryAgentRegistry:
    """Crée et peuple un registre agents Python."""
    registry = InMemoryAgentRegistry()
    for agent in ALL_AGENTS:
        registry.register(agent)
    return registry


def register_all_agents(registry: InMemoryAgentRegistry | None = None) -> InMemoryAgentRegistry:
    """Enregistre tous les agents — point d'entrée plug-and-play."""
    reg = registry or InMemoryAgentRegistry()
    for agent in ALL_AGENTS:
        if reg.get(agent.definition.id) is None:
            reg.register(agent)
    return reg


def list_agent_ids() -> list[str]:
    return [a.definition.id for a in ALL_AGENTS]


def list_domains() -> list[str]:
    return sorted({a.definition.domain for a in ALL_AGENTS})


__all__ = [
    "ALL_AGENTS",
    "DEFAULT_TOOLS",
    "ToolDefinition",
    "create_registry",
    "register_all_agents",
    "list_agent_ids",
    "list_domains",
]
