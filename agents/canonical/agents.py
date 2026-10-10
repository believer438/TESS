"""Contrats et stubs exécutables des quatre agents métier T.E.S.S."""

from __future__ import annotations

from dataclasses import dataclass, field

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent


@dataclass
class CanonicalAgent(BaseAgent):
    implemented = False
    _definition: AgentDefinition
    _event_bus: object | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self._event_bus)

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        # La compréhension et l'exécution appartiennent à l'orchestrateur et
        # aux tools. Cet agent ne fabrique jamais une confirmation d'action.
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="ACCEPTED",
            message=(
                f"{self.definition.name} a reçu la demande; aucune action externe "
                "n'est déclarée exécutée sans résultat vérifié d'un tool."
            ),
            output={
                "handled": True,
                "action_executed": False,
                "mission_id": input.mission_id,
                "available_tools": list(self.definition.tools),
            },
        )

    async def health(self) -> dict[str, str | bool]:
        return {
            "status": "healthy",
            "implemented": self.implemented,
            "details": f"{self.definition.name} est une définition de référence; ses outils ne sont pas exécutés.",
        }


def _agent(**kwargs: object) -> CanonicalAgent:
    return CanonicalAgent(_definition=AgentDefinition(**kwargs))  # type: ignore[arg-type]


SUPPORT_AGENT = _agent(
    id="support-agent", name="SupportAgent", domain="support",
    description="Assistance générale, orientation, dossiers et suivi.",
    permissions=["support:read", "case:read", "case:create", "followups:create"],
    tools=["case.create", "case.get", "case.add_event", "follow_up.create", "search_knowledge"],
    scope=["support", "administrative", "social", "cases"],
    can=["répondre aux questions générales", "orienter un citoyen", "créer et suivre un dossier"],
    cannot=["exécuter une action externe sans tool autorisé", "inventer un statut ou une source"],
    keywords=["aide", "dossier", "administration", "suivi", "assistance"],
)

CITY_AGENT = _agent(
    id="city-agent", name="CityAgent", domain="city",
    description="Ville, risques urbains, signalements et urgences.",
    permissions=["geo:read", "incident:create", "emergency:report"],
    tools=["search_place", "case.create", "report_incident", "result_verification"],
    scope=["city", "risks", "emergency", "infrastructure"],
    can=["qualifier un signalement", "collecter les informations d'urgence", "suivre une intervention"],
    cannot=["confirmer un fait non vérifié", "déclarer un secours contacté sans preuve"],
    risk_level="CRITICAL", keywords=["ville", "route", "danger", "incendie", "urgence", "signalement"],
)

MARKET_AGENT = _agent(
    id="market-agent", name="MarketAgent", domain="commerce",
    description="Commerce B-Market, produits, commandes, livraisons et litiges.",
    permissions=["commerce:read", "commerce:cart", "commerce:order"],
    tools=["search_products", "get_product", "add_to_cart", "payment_status", "result_verification"],
    scope=["market", "commerce", "orders", "delivery", "disputes"],
    can=["consulter le catalogue réel", "suivre une commande", "préparer une action commerciale"],
    cannot=["inventer un prix ou une disponibilité", "confirmer un achat sans résultat vérifié"],
    keywords=["produit", "commande", "livraison", "vendeur", "prix", "réclamation"],
)

BANK_AGENT = _agent(
    id="bank-agent", name="BankAgent", domain="finance",
    description="Consultations financières et opérations autorisées.",
    permissions=["banking:read", "payment:request"],
    tools=["get_balance", "payment_status", "result_verification"],
    scope=["bank", "banking", "finance", "payments"],
    can=["consulter une donnée financière autorisée", "vérifier un paiement", "préparer une opération soumise à policy"],
    cannot=["inventer un solde ou une transaction", "confirmer un paiement sans preuve"],
    risk_level="CRITICAL", keywords=["banque", "solde", "paiement", "transaction", "compte"],
)

CANONICAL_AGENTS = [SUPPORT_AGENT, CITY_AGENT, MARKET_AGENT, BANK_AGENT]
