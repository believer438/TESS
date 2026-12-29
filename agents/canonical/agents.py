"""Agents métier canoniques, exécutés via les outils vérifiés de T.E.S.S."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent
from core.events.bus import EventType


@dataclass
class CanonicalAgent(BaseAgent):
    implemented = True
    _definition: AgentDefinition
    _event_bus: object | None = field(default=None, repr=False)
    _tool_registry: Any | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        BaseAgent.__init__(self, self._event_bus)

    @property
    def definition(self) -> AgentDefinition:
        return self._definition

    def bind_tool_registry(self, registry: Any) -> None:
        self._tool_registry = registry

    async def handle(self, input: AgentHandleInput) -> AgentHandleResult:
        tool_id = str(input.context.get("capability") or "")
        if tool_id not in self.definition.tools:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="Cette capacité n'est pas déclarée par l'agent.",
                output={"executed": False, "error": "undeclared_capability", "tool_id": tool_id},
            )
        if self._tool_registry is None:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="Le registre d'outils n'est pas configuré.",
                output={"executed": False, "error": "tool_registry_unavailable", "tool_id": tool_id},
            )
        definition = self._tool_registry.get(tool_id)
        if definition is None:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="L'outil demandé n'est pas enregistré.",
                output={"executed": False, "error": "tool_unregistered", "tool_id": tool_id},
            )

        arguments = input.context.get("tool_arguments", {})
        if not isinstance(arguments, dict):
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message="Les arguments de l'outil sont invalides.",
                output={"executed": False, "error": "invalid_arguments", "tool_id": tool_id},
            )
        required = set(definition.required_inputs)
        required.update(definition.input_schema.get("required", []))
        missing = sorted(name for name in required if arguments.get(name) in (None, ""))
        if missing:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="WAITING_USER",
                message=(
                    f"Il manque un paramètre pour {definition.name}: "
                    f"{', '.join(missing)}."
                ),
                output={
                    "executed": False,
                    "requires_user_input": True,
                    "missing_fields": missing,
                    "tool_id": tool_id,
                },
            )

        request_context = input.context.get("request_context")
        confirmed = (
            isinstance(request_context, dict)
            and request_context.get("confirmed") is True
        )
        if definition.confirmation_required and not confirmed:
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="WAITING_USER",
                message=f"Une confirmation explicite est requise avant {definition.name}.",
                output={"executed": False, "requires_confirmation": True, "tool_id": tool_id},
            )

        correlation_id = str(input.context.get("correlation_id") or input.correlation_id)
        event_context = {
            "tool_id": tool_id,
            "agent_id": self.definition.id,
            "mission_id": input.mission_id,
            "task_id": input.context.get("task_id"),
        }
        try:
            execution_context = {
                key: input.context[key]
                for key in (
                    "session_id", "mission_id", "task_id", "correlation_id",
                    "idempotency_key",
                )
                if input.context.get(key) is not None
            }
            await self.emit(
                EventType.TOOL_EXECUTION_STARTED,
                correlation_id,
                event_context,
            )
            async_execute = getattr(self._tool_registry, "execute_async", None)
            if callable(async_execute):
                result = await async_execute(
                    tool_id,
                    str(input.context.get("user_id", "")),
                    arguments,
                    agent_id=self.definition.id,
                    permissions=list(input.context.get("user_permissions", [])),
                    confirmed=confirmed,
                    execution_context=execution_context,
                )
            else:
                # Compatibility for small external registries implementing
                # the previous synchronous contract.
                result = await asyncio.to_thread(
                    self._tool_registry.execute,
                    tool_id,
                    str(input.context.get("user_id", "")),
                    arguments,
                    agent_id=self.definition.id,
                    permissions=list(input.context.get("user_permissions", [])),
                    confirmed=confirmed,
                )
        except (KeyError, PermissionError, ValueError) as exc:
            await self.emit(
                EventType.TOOL_EXECUTION_FINISHED,
                correlation_id,
                {
                    **event_context,
                    "tool_status": "REJECTED",
                    "verified": False,
                    "error_code": type(exc).__name__,
                },
            )
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message=f"L'outil a refusé la demande: {exc}",
                output={"executed": False, "error": type(exc).__name__, "tool_id": tool_id},
            )
        except Exception as exc:
            await self.emit(
                EventType.TOOL_EXECUTION_FINISHED,
                correlation_id,
                {
                    **event_context,
                    "tool_status": "ERROR",
                    "verified": False,
                    "error_code": type(exc).__name__,
                },
            )
            raise

        verified = (
            str(result.get("status", "")).upper() == "SUCCESS"
            and result.get("verified") is True
            and str(result.get("mode", "")).upper() not in {"MOCK", "SIMULATED"}
        )
        await self.emit(
            EventType.TOOL_EXECUTION_FINISHED,
            correlation_id,
            {
                **event_context,
                "tool_status": str(result.get("status") or "UNKNOWN").upper()[:64],
                "verified": verified,
            },
        )
        result_data = result.get("data")
        submission_status = (
            result_data.get("submission_status") if isinstance(result_data, dict) else None
        )
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="COMPLETED" if verified else "REJECTED",
            message=(
                (
                    "Le brouillon de signalement est enregistré dans TESS; "
                    "il n'a pas été transmis."
                    if submission_status == "NOT_SENT"
                    else f"{definition.name} exécuté et vérifié."
                )
                if verified
                else f"{definition.name} n'a pas renvoyé de résultat réel vérifié."
            ),
            output={
                "tool_id": tool_id,
                "executed": verified,
                "verified": verified,
                "provider_state": "VERIFIED" if verified else "UNAVAILABLE",
                "result": result,
                "mission_id": input.mission_id,
            },
        )

    async def health(self) -> dict[str, str | bool]:
        return {
            "status": "healthy",
            "implemented": self.implemented,
            "details": (
                f"{self.definition.name} exécute les capacités par le Tool Registry "
                "et les connecteurs TESS."
            ),
        }


def _agent(**kwargs: object) -> CanonicalAgent:
    return CanonicalAgent(_definition=AgentDefinition(**kwargs))  # type: ignore[arg-type]


SUPPORT_AGENT = _agent(
    id="support-agent", name="SupportAgent", domain="support",
    description="Assistance générale, orientation, dossiers et suivi.",
    permissions=[
        "support:read", "case:read", "case:create", "case:update", "followups:create",
    ],
    tools=["case.create", "case.get", "case.add_event", "follow_up.create", "search_knowledge"],
    scope=["support", "administrative", "social", "cases"],
    can=["répondre aux questions générales", "orienter un citoyen", "créer et suivre un dossier"],
    cannot=["exécuter une action externe sans tool autorisé", "inventer un statut ou une source"],
    keywords=["aide", "dossier", "administration", "suivi", "assistance"],
)

CITY_AGENT = _agent(
    id="city-agent", name="CityAgent", domain="city",
    description="Recherche territoriale locale et préparation de brouillons de signalement.",
    permissions=["geo:read", "incident:create", "emergency:report", "case:create"],
    tools=["search_place", "city.report_draft", "send_emergency_alert"],
    scope=["city", "risks", "emergency", "infrastructure"],
    can=[
        "rechercher un lieu dans la connaissance territoriale locale",
        "préparer un brouillon privé de signalement sans le transmettre",
        "collecter les informations utiles à une demande d'urgence",
    ],
    cannot=["confirmer un fait non vérifié", "déclarer un secours contacté sans preuve"],
    risk_level="CRITICAL", keywords=["ville", "route", "danger", "incendie", "urgence", "signalement"],
)

MARKET_AGENT = _agent(
    id="market-agent", name="MarketAgent", domain="commerce",
    description="Recherche de produits et consultation de fiches dans B-Market.",
    permissions=["commerce:read"],
    tools=["search_product", "get_product"],
    scope=["market", "commerce", "products", "catalog"],
    can=[
        "rechercher des produits dans le catalogue B-Market",
        "consulter le détail d'un produit retourné par B-Market",
    ],
    cannot=["inventer un prix ou une disponibilité", "confirmer un achat sans résultat vérifié"],
    keywords=["produit", "commande", "livraison", "vendeur", "prix", "réclamation"],
)

BANK_AGENT = _agent(
    id="bank-agent", name="BankAgent", domain="finance",
    description="Consultation de solde et vérification du statut d'un paiement.",
    permissions=["banking:read"],
    # La vérification finale d'une opération appartient à l'orchestrateur et
    # TaskReconciler; ce n'est pas un outil que le BankAgent peut s'accorder.
    tools=["get_balance", "payment_status"],
    scope=["bank", "banking", "finance", "payments"],
    can=[
        "consulter un solde fourni par une intégration autorisée",
        "vérifier le statut d'un paiement fourni par une intégration autorisée",
    ],
    cannot=["inventer un solde ou une transaction", "confirmer un paiement sans preuve"],
    risk_level="CRITICAL", keywords=["banque", "solde", "paiement", "transaction", "compte"],
)

CANONICAL_AGENTS = [SUPPORT_AGENT, CITY_AGENT, MARKET_AGENT, BANK_AGENT]
