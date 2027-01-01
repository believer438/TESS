"""Agents métier canoniques, exécutés via les outils vérifiés de T.E.S.S."""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from agents.base.agent import AgentDefinition, AgentHandleInput, AgentHandleResult, BaseAgent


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

    @staticmethod
    def _confirmation_binding(
        *, user_id: str, session_id: str, agent_id: str, tool_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        """Create a short-lived server-side binding to one exact tool operation."""
        operation = {
            "user_id": user_id,
            "session_id": session_id,
            "agent_id": agent_id,
            "tool_id": tool_id,
            "arguments": arguments,
        }
        encoded = json.dumps(operation, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        now = datetime.now(UTC)
        return {
            "user_id": user_id,
            "session_id": session_id,
            "agent_id": agent_id,
            "tool_id": tool_id,
            "operation_hash": hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
            "issued_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=10)).isoformat(),
        }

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
        confirmed = False
        if definition.confirmation_required:
            request_context = request_context if isinstance(request_context, dict) else {}
            user_id = str(input.context.get("user_id", ""))
            session_id = str(input.context.get("session_id", ""))
            binding = self._confirmation_binding(
                user_id=user_id,
                session_id=session_id,
                agent_id=self.definition.id,
                tool_id=tool_id,
                arguments=arguments,
            )
            pending_case = request_context.get("pending_case")
            collected = pending_case.get("collected", {}) if isinstance(pending_case, dict) else {}
            pending_binding = (
                collected.get("pending_action") if isinstance(collected, dict) else None
            )
            expected_hash = (
                pending_binding.get("operation_hash")
                if isinstance(pending_binding, dict)
                else None
            )
            consumed_operation = (
                isinstance(pending_binding, dict)
                and expected_hash == binding["operation_hash"]
                and pending_binding.get("user_id") == user_id
                and pending_binding.get("session_id") == session_id
                and pending_binding.get("agent_id") == self.definition.id
                and pending_binding.get("tool_id") == tool_id
                and pending_binding.get("consumed_at") is not None
            )
            if consumed_operation:
                return AgentHandleResult(
                    agent_id=self.definition.id,
                    status="WAITING_USER",
                    message=(
                        "Cette confirmation a déjà été consommée. Le résultat de l’action doit "
                        "être vérifié avant toute nouvelle tentative."
                    ),
                    output={
                        "executed": False,
                        "outcome_unknown": True,
                        "confirmation_consumed": True,
                        "tool_id": tool_id,
                    },
                )
            same_operation = (
                isinstance(pending_binding, dict)
                and expected_hash == binding["operation_hash"]
                and pending_binding.get("user_id") == user_id
                and pending_binding.get("session_id") == session_id
                and pending_binding.get("agent_id") == self.definition.id
                and pending_binding.get("tool_id") == tool_id
                and pending_binding.get("consumed_at") is None
            )
            not_expired = False
            if same_operation:
                try:
                    expiry = datetime.fromisoformat(str(pending_binding.get("expires_at")))
                    not_expired = expiry > datetime.now(UTC)
                except (TypeError, ValueError, OverflowError):
                    not_expired = False
            confirmation_requested = request_context.get("confirmed") is True
            confirmed = confirmation_requested and same_operation and not_expired
            if confirmed:
                consume = getattr(self._tool_registry, "consume_confirmation", None)
                case_id = pending_case.get("case_id") if isinstance(pending_case, dict) else None
                claim_succeeded = bool(
                    callable(consume)
                    and case_id
                    and await consume(
                        case_id=str(case_id),
                        user_id=user_id,
                        session_id=session_id,
                        operation_hash=binding["operation_hash"],
                    )
                )
                if not claim_succeeded:
                    return AgentHandleResult(
                        agent_id=self.definition.id,
                        status="WAITING_USER",
                        message=(
                            "Cette confirmation n’a pas pu être réservée une seule fois. "
                            "Le résultat peut être incertain; vérifiez l’état du dossier "
                            "avant de réessayer."
                        ),
                        output={
                            "executed": False,
                            "outcome_unknown": True,
                            "confirmation_claim_failed": True,
                            "tool_id": tool_id,
                        },
                    )
            if not confirmed:
                preview = {
                    "tool_id": tool_id,
                    "name": definition.name,
                    "parameters": arguments,
                }
                if confirmation_requested and not (same_operation and not_expired):
                    reason = (
                        "L’action a changé ou sa confirmation a expiré; vérifiez puis "
                        "confirmez à nouveau."
                    )
                elif confirmation_requested:
                    reason = (
                        "La confirmation ne peut pas être verrouillée; l’action reste en attente."
                    )
                else:
                    reason = f"Une confirmation explicite est requise avant {definition.name}."
                return AgentHandleResult(
                    agent_id=self.definition.id,
                    status="WAITING_USER",
                    message=reason,
                    output={
                        "executed": False,
                        "requires_confirmation": True,
                        "tool_id": tool_id,
                        "confirmation_preview": preview,
                        "confirmation_binding": binding,
                    },
                )

        try:
            execution_context = {
                key: input.context[key]
                for key in (
                    "session_id", "mission_id", "task_id", "correlation_id",
                    "idempotency_key",
                )
                if input.context.get(key) is not None
            }
            pending_case = (
                request_context.get("pending_case")
                if isinstance(request_context, dict)
                else None
            )
            pending_case_id = pending_case.get("case_id") if isinstance(pending_case, dict) else None
            if isinstance(pending_case_id, str) and pending_case_id:
                execution_context["case_id"] = pending_case_id
            async_execute = getattr(self._tool_registry, "execute_async", None)
            if callable(async_execute):
                execution_context["correlation_id"] = str(
                    input.context.get("correlation_id") or input.correlation_id
                )
                result = await async_execute(
                    tool_id,
                    str(input.context.get("user_id", "")),
                    arguments,
                    agent_id=self.definition.id,
                    permissions=list(input.context.get("user_permissions", [])),
                    confirmed=confirmed,
                    confirmation_claimed=confirmed,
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
            return AgentHandleResult(
                agent_id=self.definition.id,
                status="REJECTED",
                message=f"L'outil a refusé la demande: {exc}",
                output={"executed": False, "error": type(exc).__name__, "tool_id": tool_id},
            )
        except Exception as exc:
            raise

        verified = (
            str(result.get("status", "")).upper() == "SUCCESS"
            and result.get("verified") is True
            and str(result.get("mode", "")).upper() not in {"MOCK", "SIMULATED"}
        )
        result_data = result.get("data")
        submission_status = (
            result_data.get("submission_status") if isinstance(result_data, dict) else None
        )
        provider_status = (
            result_data.get("status") if isinstance(result_data, dict) else None
        )
        if provider_status == "ACCEPTED_BY_PROVIDER":
            completion_message = (
                "Le fournisseur a accepté la demande de communication; la livraison "
                "au destinataire ou la fin de l'appel reste à confirmer."
            )
        elif submission_status == "NOT_SENT":
            completion_message = (
                "Le brouillon de signalement est enregistré dans TESS; il n'a pas été transmis."
            )
        else:
            completion_message = f"{definition.name} exécuté et vérifié."
        return AgentHandleResult(
            agent_id=self.definition.id,
            status="COMPLETED" if verified else "REJECTED",
            message=(
                completion_message
                if verified
                else f"{definition.name} n'a pas renvoyé de résultat réel vérifié."
            ),
            output={
                "tool_id": tool_id,
                "executed": verified,
                "verified": verified,
                "provider_state": (
                    "ACCEPTED_BY_PROVIDER"
                    if provider_status == "ACCEPTED_BY_PROVIDER"
                    else ("VERIFIED" if verified else "UNAVAILABLE")
                ),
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
    risk_level="CRITICAL", keywords=[
        "ville", "route", "nid-de-poule", "voirie", "infrastructure", "danger",
        "incendie", "urgence", "signalement", "mairie",
    ],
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
    keywords=[
        "produit", "produits", "catalogue", "chercher", "rechercher", "achat",
        "acheter", "achète", "commande", "livraison", "vendeur", "prix", "réclamation",
    ],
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
    risk_level="CRITICAL", keywords=[
        "banque", "solde", "paiement", "transaction", "compte", "transfert",
        "transfère", "virement", "envoyer", "argent", "payer",
    ],
)

CALL_AGENT = _agent(
    id="call-agent", name="CallAgent", domain="communication",
    description="Orchestration d'appels vocaux via un opérateur autorisé.",
    permissions=["communication:call"],
    tools=["make_call"],
    scope=["communication", "voice", "calls"],
    can=["demander un appel vers une destination explicitement fournie et confirmée"],
    cannot=[
        "déclencher un appel sans confirmation explicite",
        "inventer une destination ou prétendre qu'un appel indisponible a abouti",
    ],
    risk_level="HIGH", keywords=["appeler", "appel", "téléphone", "contacter", "communication"],
)

CANONICAL_AGENTS = [SUPPORT_AGENT, CITY_AGENT, MARKET_AGENT, BANK_AGENT, CALL_AGENT]
