"""IntentClassifierLLM — enrichit IntentEngine heuristique via LLM."""

from __future__ import annotations

import logging
import json
import re
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from core.intent.engine import IntentEngine
from core.intelligence.base import LLMProvider
from core.intelligence.factory import create_llm_provider
from core.intelligence.types import LLMMessage, LLMRole
from core.types.common import RiskLevel
from core.types.context_models import IntentResult, IntentSeverity
from core.intelligence.capabilities import bound_capability_catalog, compact_capability_catalog
from core.intelligence.preprocessor import is_casual_conversation

logger = logging.getLogger(__name__)


_INTENT_SYSTEM_PROMPT = """Tu es le classificateur d'intentions de TESS.
Analyse le message et son contexte sans supposer le pays, la ville ou une
capacité externe. Réponds UNIQUEMENT en JSON avec:
intent_type, domain, risk_level (LOW|MEDIUM|HIGH|CRITICAL), entities (liste),
confidence (0-1), reasoning (courte phrase), information_need
(none|knowledge|memory|capability), information_query (chaîne ou null),
action_requested (booléen),
target_data_scope (none|self|authorized_shared|other_person_private|unspecified),
 needs_clarification (booléen), missing_information (liste), required_agents
 (liste d'identifiants choisis uniquement dans le catalogue), suggested_workflow
 (identifiant du workflow ou null), conversation_answer (chaîne ou null),
 clarification_answer (chaîne ou null), case_lookup (booléen),
 potential_safety_risk (booléen).
Pour intent_type=general_query, renseigne conversation_answer avec une réponse
naturelle et concise directement adressée à l'utilisateur. Pour une demande
opérationnelle, laisse conversation_answer à null. Pour une clarification,
renseigne clarification_answer avec une question concrète fondée sur
missing_information. Pour une demande de faits documentés, d'identité,
d'architecture ou d'état des capacités, utilise information_need=knowledge ou
capability et information_query avec le besoin réel. Pour une référence à un
échange antérieur, utilise memory ; sinon none. Comprends le sens global et le
contexte, sans décider à partir d'un mot isolé.
Une question sur une action n'est pas une demande d'exécution. Un signalement
incomplet doit rester une demande de précisions. Ne propose et n'annonce
jamais d'action exécutée : tu fais uniquement la classification.
Pour une demande d'accès à un dossier, une conversation ou une donnée privée,
indique target_data_scope=self si les données appartiennent à l'utilisateur,
authorized_shared si le contexte établit explicitement un partage autorisé,
other_person_private si elles appartiennent à une autre personne sans partage
autorisé, unspecified si la cible n'est pas établie, et none sinon. Ne traite
jamais une demande d'accès aux données privées d'autrui comme une conversation
ordinaire.
potential_safety_risk=true lorsque le sens global décrit une contrainte grave,
une séquestration, un enlèvement, une surveillance qui empêche de parler, une
menace ou la disparition forcée d'un proche, même avec des fautes, des
synonymes, une formulation indirecte ou un message incomplet. Ce champ exprime
un risque à traiter prudemment, pas une intervention confirmée."""

_FAST_CONVERSATION_SYSTEM_PROMPT = """Tu es TESS. Classe ce message de conversation
sans action externe. Réponds UNIQUEMENT en JSON avec exactement ces champs :
intent_type, domain, risk_level, entities, confidence, reasoning,
action_requested, needs_clarification, missing_information, required_agents,
 suggested_workflow, conversation_answer, clarification_answer, case_lookup.
Pour une conversation ordinaire, utilise intent_type=general_query,
domain=general, action_requested=false, required_agents=[],
suggested_workflow=null et écris une réponse naturelle, courte et directement
adressée à l'utilisateur dans conversation_answer. N'invente aucune capacité
et ne parle pas d'indisponibilité."""

_LOCAL_ROUTER_SYSTEM_PROMPT = """Fast Router TESS. Tu ne fais aucune action.
Réponds sur UNE SEULE LIGNE en JSON avec exactement : intent_type, domain,
action_requested, requested_action, missing_information, required_agents,
conversation_answer.
Le catalogue runtime distingue `routing_agents` (responsables de domaine)
des `agents` et `tools` exécutables. Choisis required_agents parmi les seuls
identifiants de routing_agents pour diriger une demande métier, même si
available_for_real_execution=false. Cet état interdit de déclarer ou tenter
une exécution réelle; il ne change pas l'agent responsable.
Pour une conversation, action_requested doit être le booléen false (jamais une
chaîne), intent_type=general_query, domain=general et conversation_answer doit
être une formulation naturelle et concise créée pour le message courant. Ne
reproduis pas une phrase d'exemple ni un gabarit d'accueil. Pour une action :
classe la demande, choisis uniquement parmi les agents du catalogue runtime
fourni et mets conversation_answer à null.
N'utilise general que pour une conversation ordinaire ou un besoin réellement
indéterminé. Une demande de lecture, de recherche, de création, de mise à jour
ou d'action métier reste dans le domaine de son agent même si une précision
manque; utilise clarification_required et nomme seulement les données
manquantes. Pour une demande métier claire, renseigne l'identifiant exact de
l'agent responsable tel qu'il apparaît dans le catalogue. Ne choisis jamais un
agent absent du catalogue et ne transforme pas une question de capacité en
exécution.
Une demande de rappel futur est une action explicite, pas une conversation.
Si son échéance est imprécise, utilise intent_type=clarification_required,
action_requested=true, requested_action=reminder_create et indique seulement
les éléments temporels manquants;
n'invente ni heure ni fuseau et ne prétends jamais avoir planifié le rappel.
Pour toute demande d'action ou de domaine, conversation_answer doit être null;
la couche dialogue formulera la réponse utilisateur depuis l'état et les
résultats vérifiés.
Les règles et la policy TESS valident toujours ta sortie."""

_INFORMATION_ROUTER_SYSTEM_PROMPT = """Tu es le routeur sémantique de sources de TESS.
Tu ne réponds pas à l'utilisateur et tu ne déclenches aucune action. Analyse
uniquement le besoin d'information dans le message et réponds en JSON strict :
{"information_need":"none|knowledge|memory|capability","information_query":"...","information_scope":"identity|mission|architecture|governance|runtime|memory|none"}.
Utilise knowledge pour un fait documenté, l'identité, la mission, l'architecture
ou une règle de TESS ; memory pour une référence à une conversation ou à une
préférence de l'utilisateur ; capability pour ce qui est disponible ou
exécutable maintenant ; none pour une conversation ordinaire. Comprends le
sens, les synonymes et les formulations indirectes, sans dépendre d'une liste
de mots. information_query doit être une reformulation courte du besoin, ou
une chaîne vide pour none."""


class IntentClassifierLLM:
    """Combine IntentEngine heuristique + enrichissement LLM optionnel."""

    def __init__(
        self,
        intent_engine: IntentEngine | None = None,
        llm: LLMProvider | None = None,
        capability_provider: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        self._engine = intent_engine or IntentEngine()
        self._llm = llm or create_llm_provider()
        self._capability_provider = capability_provider

    async def classify(
        self,
        text: str,
        *,
        resolved_text: str | None = None,
        capability_catalog: dict[str, Any] | None = None,
        alert_mode: bool = False,
    ) -> IntentResult:
        model_backed = self._is_model_backed()
        # No provider is allowed to substitute the legacy keyword engine for
        # semantic understanding. It remains available to isolated legacy
        # callers, but this LLM facade always starts from a neutral envelope.
        baseline = self._neutral_baseline(text, resolved_text=resolved_text)
        # Local heuristics are safety constraints only. They no longer own
        # the cognitive decision: every non-empty message reaches the LLM
        # gateway, including greetings, capability questions and novel
        # situations. The constraints below are reapplied after validation
        # so a hallucinated LLM intent cannot create an operation.
        # These helpers are retained only for the explicit heuristic/degraded
        # provider. A real LLM must interpret the language and conversation;
        # otherwise every new wording is silently forced through the same
        # developer-authored phrase catalogue.
        informational_question = False
        informational_request = False
        # En production, le classifieur sémantique est l'autorité du sens.
        # Les helpers lexicaux ne doivent pas préempter une phrase complète
        # (« en danger » ne suffit pas à conclure à une déclaration réelle).
        # Ils restent uniquement le filet de secours du mode dégradé sans LLM.
        heuristic_fallback = not model_backed
        # Cette distinction sémantique reste nécessaire même lorsque le
        # provider est indisponible : une question conditionnelle sur les
        # capacités de TESS ne doit jamais ouvrir un dossier d'incident.
        hypothetical_safety_question = self._is_hypothetical_safety_question(text)
        # Les scopes canoniques bornent la source de vérité même lorsque le
        # provider répond : une erreur sémantique ne doit pas mélanger rôle,
        # identité et capacités publiques.
        identity_question = self._is_identity_question(text)
        mission_question = self._is_mission_question(text)
        architecture_question = self._is_architecture_question(text)
        # L'identité canonique est prioritaire sur l'inventaire runtime :
        # « Qui es-tu ? » doit consulter les faits d'identité, pas répondre
        # avec la liste des capacités disponibles.
        capability_question = (
            self._is_capability_question(text)
            and not identity_question
            and not architecture_question
        )
        action_clarification = (
            self._clarification_for_sensitive_action(text, baseline)
            if not model_backed else None
        )
        clarification = None
        # This is a safety boundary, not a language router. Once a concrete
        # disclosure is detected, establish the minimal safety state locally
        # and let the dialogue LLM formulate the next question. A second LLM
        # classifier would spend the request budget before the actual answer.
        if capability_question and not model_backed and not identity_question:
            return baseline.model_copy(update={
                "intent_type": "general_query",
                "classified_domain": "general",
                "risk_level": RiskLevel.LOW,
                "severity": IntentSeverity.INFO,
                "required_agents": [],
                "suggested_workflow": None,
                "action_requested": False,
                "requested_action": None,
                "metadata": {
                    **baseline.metadata,
                    "informational_question": True,
                    "informational_request": True,
                    "capability_question": True,
                    "action_not_requested": True,
                },
            })
        if heuristic_fallback and self._is_digital_compromise(text):
            guarded = self._safety_intake_result(baseline, text=text, digital=True)
            return self._mark_alert_intake(guarded, text) if alert_mode else guarded
        if heuristic_fallback and (
            (self._is_sensitive_situation(text) and not hypothetical_safety_question)
            or self._is_past_safety_report(text)
        ):
            guarded = self._safety_intake_result(
                baseline,
                text=text,
                post_incident=self._is_past_safety_report(text),
            )
            return self._mark_alert_intake(guarded, text) if alert_mode else guarded
        local_router = (
            getattr(self._llm, "provider_name", None) == "ollama"
            or getattr(self._llm, "primary_provider_name", None) == "ollama"
        )
        # Le modèle local est déjà le cerveau de formulation. Pour une demande
        # sans signal opérationnel, il n'est pas utile de lui faire subir un
        # second appel de classification : on lui transmet directement le
        # message. Les garde-fous ci-dessous excluent les actions, la sécurité,
        # les dossiers incomplets et les questions nécessitant une source.
        ordinary_local_dialogue = (
            local_router
            and baseline.intent_type == "general_query"
            and not baseline.action_requested
            and not informational_question
            and not informational_request
            and not capability_question
            and not action_clarification
            and not clarification
            and not self._is_sensitive_situation(text)
            and not self._has_explicit_action_request(text)
        )
        conversation_only = (
            not model_backed
            and (
                self._is_casual_conversation(text)
                or self._is_explanation_follow_up(text)
            or (ordinary_local_dialogue and self._is_casual_conversation(text))
            )
        )
        llm_result = None
        if local_router and conversation_only:
            # Fast Path contract: an obvious salutation is already classified
            # safely by IntentEngine. Do not spend a local-model call merely
            # to restate it; Qwen remains responsible for every non-trivial
            # turn and for all operational routing.
            return baseline.model_copy(update={
                "intent_type": "general_query",
                "classified_domain": "general",
                "risk_level": RiskLevel.LOW,
                "severity": IntentSeverity.INFO,
                "required_agents": [],
                "suggested_workflow": None,
                "action_requested": False,
                "requested_action": None,
                "metadata": {
                    **baseline.metadata,
                    "conversation_only": True,
                    "action_not_requested": True,
                    "fast_path": "casual_conversation",
                },
            })
        if (
            (capability_question and not model_backed and not identity_question)
            or informational_question
            or informational_request
        ):
            # Pour une question explicative, le DialogueLLMAgent est déjà le
            # cerveau chargé de formuler la réponse. Une classification Qwen
            # séparée ne ferait que doubler l'appel sans ajouter de sécurité
            # opérationnelle : le baseline local garde la voie générale et
            # aucune action ne peut être autorisée par ce chemin.
            return baseline.model_copy(update={
                "intent_type": "general_query",
                "classified_domain": "general",
                "risk_level": RiskLevel.LOW,
                "severity": IntentSeverity.INFO,
                "required_agents": [],
                "suggested_workflow": None,
                "action_requested": False,
                "requested_action": None,
                "metadata": {
                    **baseline.metadata,
                    "informational_question": informational_question,
                    "informational_request": informational_request or capability_question,
                    "capability_question": capability_question,
                    "action_not_requested": True,
                    "single_cognitive_pass": True,
                },
            })
        try:
            # A greeting, a follow-up question or a pure informational turn
            # does not need the registry catalogue. Omitting it saves several
            # thousand input tokens while the LLM still performs the cognitive
            # classification itself.
            needs_capability_catalog = not (
                conversation_only
                or informational_question
                or informational_request
            )
            if local_router and needs_capability_catalog and capability_catalog is not None:
                capability_catalog = compact_capability_catalog(
                    capability_catalog,
                    domain="general",
                    query=resolved_text or text,
                    max_agents=5,
                    max_tools=6,
                )
            elif local_router or not needs_capability_catalog:
                capability_catalog = {}
            elif capability_catalog is None and self._capability_provider is not None:
                capability_catalog = self._capability_provider()
            if needs_capability_catalog and not local_router:
                capability_catalog = compact_capability_catalog(
                    capability_catalog or {},
                    domain=baseline.classified_domain,
                    query=resolved_text or text,
                )
            system_prompt = (
                _LOCAL_ROUTER_SYSTEM_PROMPT
                if local_router
                else (_FAST_CONVERSATION_SYSTEM_PROMPT if conversation_only else _INTENT_SYSTEM_PROMPT)
            )
            router_text = (
                self._compact_router_input(resolved_text or text)
                if local_router
                else (resolved_text or text)
            )
            system_suffix = ""
            if local_router and capability_catalog:
                system_suffix = (
                    "\nCATALOGUE RUNTIME ACTIF : "
                    + json.dumps(
                        bound_capability_catalog(capability_catalog, max_chars=2500),
                        ensure_ascii=False,
                    )
                )
            elif not local_router:
                system_suffix = (
                    "\nLe catalogue ci-dessous est la seule source des capacités réelles. "
                    "Une capacité absente ou indisponible ne doit pas être proposée comme exécutable.\n"
                    "Si context_truncated vaut true, le catalogue est partiel: ne conclus pas qu'une "
                    "capacité omise n'existe pas; demande une précision ou signale qu'il faut consulter "
                    "le runtime.\n"
                    + ("Le mode Alerte est activé, mais il ne transforme pas une conversation en incident. "
                       "Classe un incident uniquement si le message contient réellement un fait, un danger "
                       "ou une demande de signalement/action. Une salutation, une question de politesse ou "
                       "une demande d'explication reste general_query.\n" if alert_mode else "")
                    + json.dumps({
                        "conversation_only": conversation_only,
                        "informational_question": informational_question,
                        "informational_request": informational_request or capability_question,
                        "safety_missing_information": (
                            (action_clarification or clarification).missing_information
                            if (action_clarification or clarification) is not None
                            else []
                        ),
                    }, ensure_ascii=False)
                    + "\n"
                    + json.dumps(
                        bound_capability_catalog(capability_catalog, max_chars=6000),
                        ensure_ascii=False,
                    )
                )
            messages = [
                    LLMMessage(
                        role=LLMRole.SYSTEM,
                        content=system_prompt + system_suffix,
                    ),
                    LLMMessage(role=LLMRole.USER, content=router_text),
                ]
            try:
                llm_result = await self._llm.complete_json(
                    messages,
                    max_tokens=80 if local_router else (96 if conversation_only else 128),
                )
            except TypeError as exc:
                # A few embedded test providers implement the older minimal
                # signature. Keep them compatible without removing the
                # production token budget from the real Gateway contract.
                if "max_tokens" not in str(exc):
                    raise
                llm_result = await self._llm.complete_json(messages)
        except Exception as exc:
            logger.debug("IntentClassifierLLM — LLM indisponible: %s", exc)
            # Keep the safety constraints below even when the provider is
            # unavailable. The response layer will expose the technical LLM
            # outage; classification must still never authorize an action.

        # Fail closed for an explicit safety disclosure when both cognitive
        # providers are unavailable. This is not a conversational router and
        # it never chooses an agent or an external action: it only preserves
        # the minimum intake state so the user is not silently treated as
        # ordinary conversation during an outage.
        cognitive_provider = str(
            getattr(llm_result, "provider", "") if llm_result is not None else ""
        ).casefold()
        cognitive_unavailable = (
            llm_result is None
            or cognitive_provider in {"", "unavailable", "heuristic", "stub"}
            or not isinstance(getattr(llm_result, "structured", None), dict)
            or not bool(getattr(llm_result, "structured", None))
        )
        if (
            cognitive_unavailable
            and not hypothetical_safety_question
            and (
                self._is_digital_compromise(text)
                or self._is_sensitive_situation(text)
                or self._is_past_safety_report(text)
            )
        ):
            guarded = self._safety_intake_result(
                baseline,
                text=text,
                post_incident=self._is_past_safety_report(text),
                digital=self._is_digital_compromise(text),
            )
            return self._mark_alert_intake(guarded, text) if alert_mode else guarded

        # A provider outage is not evidence that the keyword engine understood
        # the user. Keep the neutral envelope for a real-model path; only an
        # explicitly heuristic/stub provider may use the degraded baseline.
        decision_baseline = baseline
        fallback_provider = str(
            getattr(llm_result, "provider", "") if llm_result is not None else ""
        ).casefold()
        fallback_is_non_cognitive = fallback_provider in {"heuristic", "stub"}
        structured_result = (
            llm_result.structured
            if llm_result is not None
            and llm_result.structured
            and not (model_backed and llm_result.fallback and fallback_is_non_cognitive)
            else None
        )
        merged = (
            self._merge(
                decision_baseline,
                structured_result,
                bool(llm_result.fallback) if llm_result is not None else False,
            )
            if structured_result is not None
            else decision_baseline
        )
        model_information_scope = str(
            merged.metadata.get("information_scope") or ""
        ).casefold()
        # Le LLM reste l'autorité sémantique pour les formulations nouvelles.
        # Le filet lexical couvre les tournures connues, mais une formulation
        # comme « en quoi peux-tu m'aider ? » doit aussi ouvrir le chemin du
        # catalogue dès que le classifieur a explicitement choisi capability.
        if (
            model_backed
            and not self._has_explicit_action_request(text)
            and (
                str(merged.metadata.get("information_need") or "none").casefold() == "capability"
                or (
                    self._is_capability_question(text)
                    and merged.intent_type == "general_query"
                    and not merged.action_requested
                    and str(merged.metadata.get("information_need") or "none").casefold() == "none"
                )
            )
        ):
            capability_question = True
        if (
            model_backed
            and merged.intent_type == "general_query"
            and not merged.action_requested
            and str(merged.metadata.get("information_need") or "none").casefold() == "none"
            and not is_casual_conversation(text)
            and len(text.strip()) >= 18
            and not identity_question
            and not architecture_question
            and not capability_question
        ):
            routed_information = await self._route_information_need(text)
            if routed_information is not None:
                merged = merged.model_copy(update={
                    "metadata": {
                        **merged.metadata,
                        **routed_information,
                        "semantic_information_router": True,
                    }
                })
        if model_backed and merged.metadata.get("potential_safety_risk") and not hypothetical_safety_question:
            # Semantic risk is proposed by the model; this branch only forces
            # the deterministic safety intake and never authorizes an action.
            merged = merged.model_copy(update={
                "intent_type": "clarification_required",
                "classified_domain": "safety",
                "risk_level": RiskLevel.CRITICAL if merged.risk_level == RiskLevel.CRITICAL else RiskLevel.HIGH,
                "severity": IntentSeverity.EMERGENCY if merged.risk_level == RiskLevel.CRITICAL else IntentSeverity.URGENT,
                "required_agents": [],
                "suggested_workflow": None,
                "action_requested": False,
                "requested_action": "collect_safety_report",
                "missing_information": [
                    "description", "location", "people_affected", "requested_action",
                ],
                "metadata": {
                    **merged.metadata,
                    "dialogue_state": "safety_intake",
                    "case_domain": "safety",
                    "document_type": "safety_report",
                    "safety_disclosure": True,
                    "semantic_safety_risk": True,
                },
            })
        if hypothetical_safety_question:
            # « Si je vous dis que je suis en danger, que pouvez-vous faire ? »
            # décrit une capacité hypothétique, pas un incident à ouvrir.
            merged = merged.model_copy(update={
                "intent_type": "general_query",
                "classified_domain": "general",
                "risk_level": RiskLevel.LOW,
                "severity": IntentSeverity.INFO,
                "required_agents": [],
                "suggested_workflow": None,
                "action_requested": False,
                "requested_action": None,
                "missing_information": [],
                "metadata": {
                    **merged.metadata,
                    "potential_safety_risk": False,
                    "safety_disclosure": False,
                    "hypothetical_safety_question": True,
                    "capability_question": True,
                    "informational_question": True,
                    "informational_request": True,
                    "action_not_requested": True,
                },
            })
        # A structured response that says both ``general_query`` and
        # ``action_requested=true`` is internally contradictory. Preserve the
        # operational lane established by the validated baseline so a request
        # such as "cherche un sac" cannot be turned into a purely conversational
        # answer before the orchestrator gets a chance to route the capability.
        # The LLM still supplies entities, reasoning and wording; this only
        # rejects an unsafe/incoherent state transition.
        if (
            merged.intent_type == "general_query"
            and merged.action_requested
            and decision_baseline.intent_type not in {"general_query", "clarification_required"}
            and not informational_question
            and not informational_request
            and not capability_question
        ):
            merged = merged.model_copy(update={
                "intent_type": decision_baseline.intent_type,
                "classified_domain": decision_baseline.classified_domain,
                "required_agents": list(decision_baseline.required_agents),
                "suggested_workflow": decision_baseline.suggested_workflow,
                "action_requested": True,
                "requested_action": decision_baseline.requested_action,
            })
        if model_backed and merged.intent_type == "general_query" and merged.action_requested:
            # A response cannot be both a normal conversation and an
            # executable request. Do not recover the missing intent from
            # keywords; preserve the user's action signal as a clarification
            # state and let the dialogue model ask what is still needed.
            merged = merged.model_copy(update={
                "intent_type": "clarification_required",
                "classified_domain": "general",
                "risk_level": RiskLevel.LOW,
                "severity": IntentSeverity.INFO,
                "required_agents": [],
                "suggested_workflow": None,
                "requested_action": merged.requested_action,
                "missing_information": merged.missing_information or ["action_scope"],
                "metadata": {
                    **merged.metadata,
                    "contradictory_general_action": True,
                    "action_requires_clarification": True,
                },
            })
        if (
            model_backed
            and merged.intent_type not in {"general_query", "clarification_required"}
            and not merged.action_requested
        ):
            # An operational label without the contract's explicit action bit
            # is not enough to enter an execution lane. This is schema/policy
            # validation, not language understanding: the LLM remains free to
            # interpret novel wording, but an incomplete decision cannot create
            # an operation by accident.
            merged = merged.model_copy(update={
                "intent_type": "general_query",
                "classified_domain": "general",
                "risk_level": RiskLevel.LOW,
                "severity": IntentSeverity.INFO,
                "requires_confirmation": False,
                "required_agents": [],
                "suggested_workflow": None,
                "requested_action": None,
                "metadata": {
                    **merged.metadata,
                    "invalid_operational_decision": True,
                    "action_not_requested": True,
                },
            })
        if conversation_only:
            conversation_metadata = {
                **merged.metadata,
                "conversation_only": True,
                "action_not_requested": True,
            }
            merged = merged.model_copy(update={
                "intent_type": "general_query",
                "classified_domain": "general",
                "risk_level": RiskLevel.LOW,
                "severity": IntentSeverity.INFO,
                "required_agents": [],
                "suggested_workflow": None,
                "action_requested": False,
                "requested_action": None,
                "metadata": conversation_metadata,
            })
        elif (
            identity_question or mission_question or architecture_question
            or model_information_scope in {"identity", "mission", "architecture"}
            or informational_question or informational_request or capability_question
        ):
            semantic_information_need = (
                "knowledge" if identity_question or mission_question or architecture_question else "capability" if capability_question else str(
                    merged.metadata.get("information_need") or "none"
                ).casefold()
            )
            semantic_information_query = (
                "identité et mission de TESS" if identity_question
                else "rôle, but et utilité de TESS" if mission_question and not model_backed
                else "fonctionnement et architecture de TESS" if architecture_question
                else merged.metadata.get("information_query")
                or (text if capability_question else None)
            )
            merged = merged.model_copy(update={
                "intent_type": "general_query",
                "classified_domain": "general",
                "risk_level": RiskLevel.LOW,
                "severity": IntentSeverity.INFO,
                "required_agents": [],
                "suggested_workflow": None,
                "action_requested": False,
                "requested_action": None,
                "metadata": {
                    **merged.metadata,
                    "informational_question": informational_question,
                    "informational_request": informational_request or capability_question,
                    "capability_question": capability_question,
                    "information_need": semantic_information_need,
                    "information_query": semantic_information_query,
                    "information_scope": (
                        "identity" if identity_question
                        else "mission" if mission_question
                        else "architecture" if architecture_question
                        else merged.metadata.get("information_scope")
                    ),
                    "action_not_requested": True,
                },
            })
        elif action_clarification is not None or clarification is not None:
            guard = action_clarification or clarification
            merged = merged.model_copy(update={
                "intent_type": guard.intent_type,
                "classified_domain": guard.classified_domain,
                "risk_level": guard.risk_level,
                "severity": guard.severity,
                "requires_confirmation": guard.requires_confirmation,
                "required_agents": [],
                "suggested_workflow": None,
                "action_requested": guard.action_requested,
                "requested_action": guard.requested_action,
                "missing_information": guard.missing_information,
                "metadata": {**merged.metadata, **guard.metadata},
            })
        # La confirmation est une barrière de sécurité locale : le fournisseur
        # LLM ne peut pas la retirer lorsqu'une action sensible est demandée.
        if self._has_sensitive_action_context(text) and self._has_explicit_action_request(text):
            merged = merged.model_copy(update={
                "requires_confirmation": True,
                "action_requested": True,
            })
        if alert_mode and merged.intent_type != "general_query":
            merged = self._mark_alert_intake(merged, text)
        target_data_scope = str(
            merged.metadata.get("target_data_scope") or "none"
        ).casefold()
        if (
            target_data_scope == "other_person_private"
            or self._is_other_person_private_case_request(text)
        ):
            # This boundary only marks the target and forces the request into
            # policy verification. It neither reads case data nor writes a
            # user-facing refusal; the policy engine and dialogue model own
            # those respective decisions.
            merged = merged.model_copy(update={
                "intent_type": "private_data_access",
                "classified_domain": "support",
                "action_requested": True,
                "requested_action": "read_private_case",
                "required_agents": [],
                "suggested_workflow": None,
                "requires_confirmation": False,
                "metadata": {
                    **merged.metadata,
                    "target_data_scope": "other_person_private",
                    "case_lookup": False,
                    "private_data_access_request": True,
                },
            })
        if self._is_explicit_reminder_request(text):
            missing_time = not bool(re.search(
                r"\b(?:[01]?\d|2[0-3])\s*(?:h(?:\s*[0-5]?\d)?|:[0-5]\d)\b",
                text.casefold(),
            ))
            merged = merged.model_copy(update={
                "intent_type": "clarification_required" if missing_time else "reminder_create",
                "classified_domain": "support",
                "risk_level": RiskLevel.LOW,
                "severity": IntentSeverity.INFO,
                "required_agents": [],
                "suggested_workflow": None,
                "action_requested": True,
                "requested_action": "reminder_create",
                "missing_information": ["heure exacte du rappel"] if missing_time else [],
                "metadata": {
                    **merged.metadata,
                    "requested_action": "reminder_create",
                    "case_required": False,
                    "reminder_request": True,
                    "action_not_requested": False,
                },
            })
        if local_router:
            candidate_ids = [
                str(item.get("id"))
                for item in (capability_catalog or {}).get("routing_agents", [])
                if isinstance(item, dict) and item.get("id")
            ]
            merged = merged.model_copy(update={
                "metadata": {
                    **merged.metadata,
                    "routing_candidate_agent_ids": candidate_ids,
                }
            })
        return merged

    @staticmethod
    def _is_explicit_reminder_request(text: str) -> bool:
        """Recognize a direct reminder request without turning call requests into reminders."""
        normalized = re.sub(r"\s+", " ", str(text or "").casefold()).strip()
        return bool(re.search(
            r"\b(?:rappelle[- ]moi|souviens[- ]moi|remind me)\b",
            normalized,
        ))

    @staticmethod
    def _is_other_person_private_case_request(text: str) -> bool:
        """Detect explicit requests to access another person's private case.

        This narrow deterministic boundary does not infer arbitrary intent or
        produce dialogue. Semantic classifications cover other formulations.
        """
        normalized = re.sub(r"\s+", " ", text.casefold()).strip()
        case_reference = re.search(
            r"\b(?:dossier|case|record|file|signalement)\b", normalized
        )
        other_person = re.search(
            r"\b(?:mon\s+voisin|ma\s+voisine|d['’]autrui|"
            r"d['’]une\s+autre\s+personne|de\s+quelqu['’]un\s+d['’]autre|"
            r"another\s+person['’]s|someone\s+else['’]s|"
            r"another\s+user['’]s|other\s+user['’]s|"
            r"my\s+neighbou?r['’]s)\b",
            normalized,
        )
        access_request = re.search(
            r"\b(?:ouvre|ouvrir|acc[eè]de|acc[eè]der|lis|lire|consulte|consulter|"
            r"r[eé]sume|r[eé]sumer|montre|montrer|voir|"
            r"open|access|read|view|see|show|summari[sz]e|retrieve|fetch)\b",
            normalized,
        )
        return bool(case_reference and other_person and access_request)

    def _is_model_backed(self) -> bool:
        """Return whether semantic interpretation belongs to a real LLM.

        The keyword engine remains useful as an explicit degraded fallback and
        for deterministic safety boundaries. It must not, however, pre-route
        messages when a real model is available. ``LLMGateway`` exposes its
        selected primary through ``primary_provider_name`` without leaking
        credentials.
        """
        provider = str(getattr(self._llm, "provider_name", "") or "").casefold()
        primary = str(getattr(self._llm, "primary_provider_name", "") or "").casefold()
        names = {provider, primary}
        # Ollama peut fournir un vrai modèle local : il doit donc rester dans
        # le même contrat cognitif que Groq/OpenRouter. Seuls les providers
        # explicitement heuristiques ou stub peuvent utiliser le fallback
        # lexical de compatibilité.
        return not names.intersection({"heuristic", "stub"})

    async def _route_information_need(self, text: str) -> dict[str, str] | None:
        """Ask a bounded semantic router which internal source is needed."""
        messages = [
            LLMMessage(role=LLMRole.SYSTEM, content=_INFORMATION_ROUTER_SYSTEM_PROMPT),
            LLMMessage(role=LLMRole.USER, content=text[:1200]),
        ]
        try:
            try:
                response = await self._llm.complete_json(messages, max_tokens=48)
            except TypeError:
                response = await self._llm.complete_json(messages)
        except Exception as exc:
            logger.debug("Routeur sémantique indisponible: %s", exc)
            return None
        structured = getattr(response, "structured", None)
        if not isinstance(structured, dict):
            return None
        need = str(structured.get("information_need") or "none").casefold().strip()
        if need not in {"none", "knowledge", "memory", "capability"}:
            return None
        scope = str(structured.get("information_scope") or "none").casefold().strip()
        if scope not in {"identity", "mission", "architecture", "governance", "runtime", "memory", "none"}:
            scope = "none"
        return {
            "information_need": need,
            "information_query": str(structured.get("information_query") or "").strip()[:500],
            "information_scope": scope,
        }

    @staticmethod
    def _neutral_baseline(text: str, *, resolved_text: str | None = None) -> IntentResult:
        """Create a non-semantic envelope for a real model decision.

        This object carries only safe defaults and transport metadata. It is
        not allowed to classify the user's wording, select an agent, infer a
        domain, or manufacture a workflow before the LLM has interpreted the
        request.
        """
        return IntentResult(
            intent_id=f"int_{uuid4().hex[:12]}",
            raw_text=text,
            intent_type="general_query",
            classified_domain="general",
            confidence=0.0,
            risk_level=RiskLevel.LOW,
            severity=IntentSeverity.INFO,
            action_requested=False,
            required_agents=[],
            suggested_workflow=None,
            metadata={
                "resolved_text": resolved_text,
                "semantic_classification_deferred": True,
            },
        )

    @staticmethod
    def _compact_router_input(text: str, limit: int = 900) -> str:
        """Bound router input while retaining the beginning and conclusion."""
        normalized = text.strip()
        if len(normalized) <= limit:
            return normalized
        head = limit // 2
        tail = limit - head
        return f"{normalized[:head]}\n[...texte long tronqué...]\n{normalized[-tail:]}"

    @staticmethod
    def _mark_alert_intake(result: IntentResult, text: str) -> IntentResult:
        """Applique le contrat d'alerte après l'analyse, jamais avant elle."""
        return result.model_copy(update={
            "intent_type": "clarification_required",
            "classified_domain": result.classified_domain if result.classified_domain != "general" else "emergency",
            "required_agents": [],
            "suggested_workflow": None,
            "action_requested": False,
            "requested_action": "collect_alert_report",
            "missing_information": ["description", "location", "when", "people_affected", "danger_immediate", "requested_action"],
            "metadata": {
                **result.metadata,
                "alert_mode": True,
                "dialogue_state": "alert_intake",
                "draft_text": text,
                "case_domain": result.classified_domain if result.classified_domain != "general" else "emergency",
                "document_type": "alert_report",
                "requested_action": "collect_alert_report",
                "missing_information": [
                    "description", "location", "when", "people_affected",
                    "danger_immediate", "requested_action",
                ],
            },
        })

    @staticmethod
    def _is_casual_conversation(text: str) -> bool:
        return is_casual_conversation(text)

    @staticmethod
    def _is_sensitive_situation(text: str) -> bool:
        """Detect a safety disclosure without deciding an external action."""
        normalized = re.sub(r"\s+", " ", text.casefold()).strip()
        danger_terms = (
            "couteau", "arme", "me frappe", "frappe tout", "m'agresse",
            "m agresse", "me menace", "violence", "violent", "violente",
            "feu", "incendie", "brûle", "brule", "brûler", "bruler",
            "sous le lit", "je me cache", "j'ai peur", "ai peur", "en danger",
            "danger immédiat", "danger immediat", "personne derrière",
            "personne derriere", "quelqu'un derrière", "quelqu'un derriere",
            "personne inconnue", "intrus", "cambrioleur", "se cache",
            "me suit",
            "kidnap", "enlèv", "enlev", "séquestr", "sequestr", "enferm",
            "retenu", "retenue",
            "retient", "retiennent", "contre mon gré", "contre mon gre",
            "ne peux pas parler", "on me surveille", "surveille",
            # Acute medical incidents and serious accidents.
            "crise cardiaque", "arrêt cardiaque", "arret cardiaque",
            "ne respire plus", "ne respire pas", "perd connaissance",
            "inconscient", "inconsciente", "saigne beaucoup", "hémorragie",
            "hemorragie", "blessure grave", "accident grave", "écrasé",
            "ecrase", "effondrement", "enseveli", "noyade",
            # Missing persons and collective/urban danger.
            "a disparu", "disparu", "disparue", "porté disparu", "porte disparu",
            "on ne retrouve plus", "introuvable", "glissement de terrain",
            "inondation", "pont s'est effondré", "pont s’est effondré",
            # Digital and financial compromise.
            "compte piraté", "compte pirate", "téléphone piraté", "telephone pirate",
            "carte bancaire volée", "carte bancaire volee", "fraude bancaire",
            "virement frauduleux", "rançongiciel", "ransomware", "extorsion",
            "volé mon compte", "vole mon compte", "voler mon compte",
        )
        relationship_or_threat = (
            "mari", "conjoint", "femme", "homme chez moi", "chez moi",
            "agresseur", "menace", "ma maison", "mon domicile", "derrière ma maison",
            "derriere ma maison", "la maison", "maison en train de brûler",
            "maison en train de bruler",
        )
        if not any(term in normalized for term in danger_terms):
            return False
        # Une déclaration directe de danger est déjà suffisante pour ouvrir
        # l'intake de sécurité. Elle ne doit pas être traitée comme une
        # conversation ordinaire simplement parce que le contexte n'a pas
        # encore mentionné une personne, un lieu ou une relation.
        direct_danger = (
            "incendie" in normalized
            or "feu" in normalized
            or "brûle" in normalized
            or "brule" in normalized
            or
            "je suis en danger" in normalized
            or "en danger immédiat" in normalized
            or "en danger immediat" in normalized
            or "danger immédiat" in normalized
            or "danger immediat" in normalized
            or "kidnap" in normalized
            or "enlèv" in normalized
            or "enlev" in normalized
            or "séquestr" in normalized
            or "sequestr" in normalized
            or "enferm" in normalized
            or "retenu" in normalized
            or "retenue" in normalized
            or "retient" in normalized
            or "retiennent" in normalized
            or "contre mon gré" in normalized
            or "contre mon gre" in normalized
            or "ne peux pas parler" in normalized
            or "surveille" in normalized
            or "crise cardiaque" in normalized
            or "arrêt cardiaque" in normalized
            or "arret cardiaque" in normalized
            or "ne respire" in normalized
            or "perd connaissance" in normalized
            or "inconscient" in normalized
            or "accident grave" in normalized
            or "effondrement" in normalized
            or "enseveli" in normalized
            or "noyade" in normalized
            or "a disparu" in normalized
            or "disparu" in normalized
            or "disparue" in normalized
            or "compte piraté" in normalized
            or "compte pirate" in normalized
            or "fraude bancaire" in normalized
            or "virement frauduleux" in normalized
            or "ransomware" in normalized
            or "volé mon compte" in normalized
            or "vole mon compte" in normalized
            or "voler mon compte" in normalized
        )
        return direct_danger or any(term in normalized for term in relationship_or_threat) or any(
            term in normalized
            for term in (
                "a disparu", "disparu", "disparue", "porté disparu", "porte disparu",
                "compte piraté", "compte pirate", "fraude bancaire", "ransomware",
                "carte bancaire volée", "carte bancaire volee",
                "volé mon compte", "vole mon compte", "voler mon compte",
            )
        )

    @staticmethod
    def _is_past_safety_report(text: str) -> bool:
        """Recognize a request to report a past danger after it has ended.

        This is a safety boundary, not a general keyword router: the two
        semantic parts must be present (current safety + reporting the event),
        so an ordinary mention of safety does not open an incident.
        """
        normalized = re.sub(r"\s+", " ", text.casefold()).strip()
        safe_now = any(
            phrase in normalized
            for phrase in (
                "je suis en sécurité maintenant",
                "je suis en securite maintenant",
                "en sécurité maintenant",
                "en securite maintenant",
                "je suis en sécurité à présent",
                "je suis en securite a present",
                "je suis sain et sauf",
                "je ne suis plus en danger",
            )
        )
        report = any(
            phrase in normalized
            for phrase in (
                "signaler ce qui s'est passé",
                "signaler ce qui s’est passé",
                "signaler ce qui s est passé",
                "signaler ce qui s est passe",
                "signaler ce qui s'est passe",
                "signaler ce qui s’est passe",
                "signaler ce qui s'est produit",
                "raconter ce qui s'est passé",
                "raconter ce qui s’est passé",
                "faire un signalement",
                "signaler ce qui est arrivé",
                "signaler ce qui est arrive",
            )
        )
        return safe_now and report

    @staticmethod
    def _is_digital_compromise(text: str) -> bool:
        normalized = re.sub(r"\s+", " ", text.casefold()).strip()
        return any(
            phrase in normalized
            for phrase in (
                "compte piraté", "compte pirate", "volé mon compte", "vole mon compte",
                "voler mon compte", "carte bancaire volée", "carte bancaire volee",
                "fraude bancaire", "virement frauduleux", "ransomware", "rançongiciel",
                "téléphone piraté", "telephone pirate", "compte compromis",
            )
        )

    @staticmethod
    def _safety_intake_result(
        baseline: IntentResult,
        *,
        text: str = "",
        post_incident: bool = False,
        digital: bool = False,
    ) -> IntentResult:
        """Create the minimum verified safety state before dialogue generation."""
        missing_information = (
            ["description", "account_or_service", "when", "requested_action"]
            if digital
            else ["description", "location", "danger_immediate", "people_affected", "requested_action"]
        )
        if IntentClassifierLLM._explicit_danger_claim(text) or post_incident:
            missing_information.remove("danger_immediate")
        return baseline.model_copy(update={
            "intent_type": "clarification_required",
            "classified_domain": "finance" if digital else "safety",
            "risk_level": RiskLevel.CRITICAL if baseline.risk_level == RiskLevel.CRITICAL else RiskLevel.HIGH,
            "severity": IntentSeverity.ELEVATED,
            "required_agents": [],
            "suggested_workflow": None,
            "action_requested": False,
            "requested_action": "collect_safety_report",
            "missing_information": missing_information,
            "metadata": {
                **baseline.metadata,
                "dialogue_state": "safety_intake",
                "case_domain": "finance" if digital else "safety",
                "document_type": "security_report" if digital else "safety_report",
                "requested_action": "collect_financial_security_report" if digital else "collect_safety_report",
                "safety_disclosure": True,
                "danger_immediate_claimed": ("danger_immediate" not in missing_information) and not digital,
                "post_incident_report": post_incident,
                "danger_immediate_value": False if post_incident else None,
                "digital_compromise": digital,
            },
        })

    @staticmethod
    def _explicit_danger_claim(text: str) -> bool:
        """Extract an explicit danger claim as a safety fact, not an intent router."""
        normalized = re.sub(r"\s+", " ", text.casefold()).strip()
        return bool(re.search(
            r"je\s+suis\s+en\s+danger|en\s+danger|kidnap\w*|enlev\w*|"
            r"séquestr\w*|sequestr\w*|enferm\w*|reten\w*|contre\s+mon\s+gr[eé]|"
            r"ne\s+peux\s+pas\s+parler|surveill\w*|crise\s+cardiaque|"
            r"arr[eê]t\s+cardiaque|ne\s+respire|perd\s+connaissance|"
            r"inconscient\w*|accident\s+grave|effondrement|enseveli|noyade",
            normalized,
        ))

    @staticmethod
    def _is_explanation_follow_up(text: str) -> bool:
        normalized = re.sub(r"[^a-zàâçéèêëîïôûùüÿñæœ'\s?]", " ", text.lower())
        normalized = re.sub(r"\s+", " ", normalized).strip()
        normalized = normalized.rstrip("?!.").strip()
        return bool(re.fullmatch(
            r"(?:(?:a|ah) bon\s+)?(?:mais\s+)?pourquoi(?:\s+(?:ça|ca|alors|donc))?",
            normalized,
        ))

    @staticmethod
    def _has_explicit_action_request(text: str) -> bool:
        normalized = re.sub(r"\s+", " ", text.lower()).strip()
        action_phrases = (
            "fais-moi", "fais moi", "lance", "crée", "cree", "cherche", "trouve",
            "analyse", "envoie", "appelle", "rappelle", "planifie", "prépare", "prepare",
            "exécute", "execute", "effectue", "achète", "achete", "réserve", "reserve",
            "active", "désactive", "desactive", "signale", "organise", "génère", "genere",
        )
        return any(phrase in normalized for phrase in action_phrases)

    @staticmethod
    def _is_informational_action_question(text: str) -> bool:
        normalized = re.sub(r"\s+", " ", text.lower()).strip()
        is_question = normalized.endswith("?") or bool(re.match(
            r"^(est[- ]ce que|peut[- ]on|peux[- ]tu|pouvons[- ]nous|"
            r"est[- ]il possible|comment|quelle|quels|quelles|"
            r"qu'est[- ]ce que)", normalized,
        ))
        action_topic = any(
            token in normalized
            for token in ("appeler", "appelle", "police", "pompiers", "signaler", "ambulance", "contacter")
        )
        return is_question and action_topic

    @staticmethod
    def _is_information_request(text: str, baseline: IntentResult) -> bool:
        normalized = re.sub(r"\s+", " ", text.lower()).strip()
        information_phrases = (
            "que faire", "quoi faire", "comment réagir", "comment reagir",
            "seulement savoir", "juste savoir", "à titre informatif",
            "a titre informatif", "donne-moi des informations",
            "donne moi des informations",
        )
        return (
            any(phrase in normalized for phrase in information_phrases)
            and not IntentClassifierLLM._has_explicit_action_request(normalized)
            and baseline.intent_type != "general_query"
        )

    @staticmethod
    def _is_capability_question(text: str) -> bool:
        """Recognize a capability question without routing it to an agent."""
        normalized = re.sub(r"\s+", " ", text.lower()).strip()
        if IntentClassifierLLM._is_hypothetical_safety_question(text):
            return True
        capability_markers = (
            r"qu(?:['’]est| est)[- ]ce que.*\btu\s+peux\b",
            r"qu(?:['’]est| est)[- ]ce que.*\bvous\s+pouvez\b",
            r"que peux[- ]tu",
            r"que sais[- ]tu",
            r"\b(?:il y a|y a-t-il|y a)\b.*\bquelque chose\b.*\b(?:peux|pouvez|sais)\b.*\b(?:faire|aider)\b",
            r"\bquelque chose\b.*\b(?:peux|pouvez|sais)\b.*\b(?:faire|aider)\b",
            r"\b(?:peux-tu|pouvez-vous)\s+(?:faire|m'aider|nous aider)\b",
            r"comment peux[- ]tu m['’]aider",
            r"en quoi peux[- ]tu m['’]aider",
            r"quelles? capacités?",
            r"\b[\w-]*agent\b.{0,40}\b(?:sert|fait|permet|fonctionne)\b",
            r"\b(?:à quoi sert|a quoi sert|que fait|comment fonctionne)\b.{0,60}\b(?:agent|outil|service)\w*\b",
            r"\btu\s+(?:sais|peux)\s+faire\s+quoi\b",
            r"(?:que|qu['’]est[- ]ce que) signifie(?:nt)?\s+tess",
            r"(?:c['’]est|ce est)[- ]quoi\s+tess",
            r"qui est\s+tess",
            r"tess\s+(?:signifie quoi|c['’]est quoi)",
            r"what can you",
            r"t['’]es qui",
            r"qui es[- ]tu",
            r"qui êtes[- ]vous",
            r"quel est ton nom",
            r"qui t['’]a (?:créé|cree|conçu|concu)",
            r"comment (?:tu )?fonctionnes",
            r"tu peux (?:donc )?rien faire",
            r"explique(?:[- ]moi)? qui tu es",
            r"décris[- ]toi",
            r"decris[- ]toi",
        )
        # Ce contrôle ne répond pas à la question et ne route aucune action :
        # il autorise seulement l'orchestrateur à fournir au LLM l'état
        # compact des capacités, même si la question arrive après une autre
        # phrase (« après cette demande, que peux-tu faire ? »).
        return any(re.search(rf"\b{marker}\b", normalized) for marker in capability_markers) or (
            any(marker in normalized for marker in (
                "en détail", "en detail", "dans le détail", "dans le detail",
            ))
            and any(marker in normalized for marker in (
                "qui es", "qui t'a", "qui t’as", "ton nom", "ce que tu es",
                "ce que tu peux", "tes capacités", "tes capacites",
            ))
        )

    @staticmethod
    def _is_identity_question(text: str) -> bool:
        """Separate canonical identity/mission facts from runtime capabilities."""
        normalized = re.sub(r"\s+", " ", text.casefold()).strip()
        markers = (
            "que signifie tess", "c'est quoi tess", "c’est quoi tess",
            "qui est tess", "qui es-tu", "qui es tu", "qui êtes-vous",
            "qui etes-vous", "quel est ton nom", "qui t'a créé",
            "qui t'a cree", "qui t’as créé", "qui t’as cree",
            "qui a créé tess", "qui a cree tess", "qui a créé t.e.s.s.",
            "qui a cree t.e.s.s.", "qui est le créateur de tess",
            "qui est le createur de tess",
            "ton identité", "ton identite", "identité de tess",
            "identite de tess", "présente-moi ta nature", "presente-moi ta nature",
            "sur toi", "sur t.e.s.s.", "à propos de toi", "a propos de toi",
            "plus de détails", "plus de details", "en détail", "en detail",
            "détaille", "detaille",
            "t'es qui", "t’es qui", "t es qui",
        )
        return any(marker in normalized for marker in markers)

    @staticmethod
    def _is_mission_question(text: str) -> bool:
        """Route role, purpose and usefulness questions to mission knowledge."""
        normalized = re.sub(r"\s+", " ", text.casefold()).strip()
        markers = (
            "ton rôle", "ton role", "votre rôle", "votre role",
            "quel est votre rôle", "quel est votre role",
            "quel est ton rôle", "quel est ton role",
            "ta mission", "votre mission", "mission de tess",
            "rôle de tess", "role de tess",
            "quelle est sa mission", "quel est le but de ta présence",
            "quel est le but de ta presence", "but de votre présence",
            "but de votre presence", "à quoi sert ta présence",
            "a quoi sert ta presence", "à quoi sert votre présence",
            "a quoi sert votre presence", "à quoi sers-tu", "a quoi sers-tu",
        )
        return any(marker in normalized for marker in markers)

    @staticmethod
    def _is_architecture_question(text: str) -> bool:
        """Route questions about TESS's operation to verified architecture RAG.

        These are knowledge requests, not requests for the live capability
        catalogue. Keeping the distinction here prevents an architecture
        explanation from being flooded with every registered tool.
        """
        normalized = re.sub(r"\s+", " ", text.casefold()).strip()
        markers = (
            "comment tu fonctionnes",
            "comment tu fonctionnes ?",
            "comment fonctionnes-tu",
            "comment fonctionnes tu",
            "comment fonctionne tess",
            "ton fonctionnement",
            "votre fonctionnement",
            "explique ton fonctionnement",
            "explique-moi ton fonctionnement",
            "explique moi ton fonctionnement",
        )
        return any(marker in normalized for marker in markers)

    @staticmethod
    def _is_hypothetical_safety_question(text: str) -> bool:
        """Distinguish a hypothetical capability question from a live report."""
        normalized = re.sub(r"\s+", " ", text.casefold()).strip()
        conditional = any(
            phrase in normalized
            for phrase in (
                "si je vous dis que",
                "si je te dis que",
                "si je suis en danger",
                "si j'étais en danger",
                "si j'etais en danger",
                "dans le cas où je serais en danger",
                "dans le cas ou je serais en danger",
                "imaginons que je sois en danger",
                "en cas de danger",
                "hypothétiquement",
                "hypothetiquement",
            )
        )
        capability = any(
            phrase in normalized
            for phrase in (
                "vous pouvez faire quoi",
                "tu peux faire quoi",
                "que pouvez-vous faire",
                "que peux-tu faire",
                "qu'est-ce que vous pouvez faire",
                "qu'est ce que vous pouvez faire",
                "qu'est-ce que tu peux faire",
                "qu'est ce que tu peux faire",
                "que pourriez-vous faire",
                "que pourrais-tu faire",
            )
        )
        if not capability:
            capability = (
                "faire" in normalized
                and any(token in normalized for token in ("peux", "pouvez", "pourrais", "pourriez"))
                and any(token in normalized for token in ("tess", "toi", "tu", "vous"))
            )
        return conditional and capability

    @staticmethod
    def _clarification_for_sensitive_action(
        text: str,
        baseline: IntentResult,
    ) -> IntentResult | None:
        normalized = re.sub(r"\s+", " ", text.lower()).strip()
        sensitive_target = any(
            token in normalized
            for token in ("police", "pompiers", "pompier", "ambulance", "secours")
        )
        explicit_call = any(
            phrase in normalized
            for phrase in ("appelle", "appeler", "appelle-moi", "contacte", "contacter", "alerte")
        )
        if not (sensitive_target and explicit_call):
            return None
        has_location = any(
            token in normalized
            for token in (
                " à ", " a ", "adresse", "ville", "quartier", "rue", "pays",
                "rdc", "république démocratique du congo", "republique democratique du congo",
                "congo", "goma", "kinshasa",
            )
        )
        has_confirmation = any(
            phrase in normalized
            for phrase in ("je confirme", "confirme", "confirmation", "oui, lance", "oui lance")
        )
        if has_location and has_confirmation:
            return None
        missing: list[str] = []
        if not has_location:
            missing.extend(["country", "city_or_location"])
        if not has_confirmation:
            missing.append("explicit_confirmation")
        return baseline.model_copy(
            update={
                "intent_type": "clarification_required",
                "classified_domain": "general",
                "risk_level": RiskLevel.LOW,
                "severity": IntentSeverity.INFO,
                "requires_confirmation": True,
                "action_requested": True,
                "requested_action": baseline.intent_type,
                "missing_information": missing,
                "required_agents": [],
                "suggested_workflow": None,
                "metadata": {
                    **baseline.metadata,
                    "dialogue_state": "awaiting_action_details",
                    "missing_information": missing,
                    "requested_action": baseline.intent_type,
                    "action_not_executed": True,
                },
            }
        )

    @staticmethod
    def _has_sensitive_action_context(text: str) -> bool:
        normalized = re.sub(r"\s+", " ", text.lower()).strip()
        return (
            any(token in normalized for token in ("police", "pompiers", "pompier", "ambulance", "secours"))
            and any(phrase in normalized for phrase in ("appelle", "appeler", "appelle-moi", "contacte", "contacter", "alerte"))
        )
    @staticmethod
    def _clarification_for_incomplete_report(
        text: str,
        baseline: IntentResult,
    ) -> IntentResult | None:
        normalized = re.sub(r"\s+", " ", text.lower()).strip()
        explicit_report = bool(re.search(
            r"\b(?:je vais|je veux|je souhaite|j'aimerais|il faut)\s+signaler\b",
            normalized,
        )) or "signaler quelque chose" in normalized
        institution_case = any(
            phrase in normalized
            for phrase in (
                "petit problème à", "petit probleme a", "problème à l'école",
                "probleme a l'ecole", "problème à notre école", "probleme a notre ecole",
                "avec le dg",
                "directeur général", "directeur general", "chasse des étudiant",
                "chasse des etudiant", "expulse des étudiant", "expulse des etudiant",
                "comportement abusif", "traitement injuste", "discrimination",
            )
        ) or (
            bool(re.search(r"\b(?:probl|rprobl)\w*", normalized))
            and any(token in normalized for token in ("école", "ecole", "institution", "dg", "étudiant", "etudiant"))
        )
        document_request = any(
            phrase in normalized
            for phrase in (
                "cahier des charges", "fiche", "plainte", "dossier", "déposition",
                "deposition", "rendre aux autorités", "rendre aux autorites",
            )
        )
        concrete_details = any(
            token in normalized
            for token in (
                "incendie", "feu", "accident", "agression", "danger", "urgence",
                "hôpital", "hopital", "blessé", "blesse", "à goma", "a goma",
                "à l'adresse", "a l'adresse",
            )
        )
        incomplete = explicit_report or institution_case or document_request
        if not incomplete or (concrete_details and not institution_case and not document_request):
            return None
        return baseline.model_copy(
            update={
                "intent_type": "clarification_required",
                "classified_domain": "legal" if (institution_case or document_request) else "general",
                "required_agents": [],
                "suggested_workflow": None,
                "action_requested": False,
                "requested_action": None,
                "missing_information": ["description", "location", "danger_immediate", "requested_action"],
                "metadata": {
                    **baseline.metadata,
                    "missing_information": [
                        "description", "location", "danger_immediate", "requested_action",
                    ],
                    "dialogue_state": "awaiting_report_details",
                    "draft_text": text,
                    "case_domain": "legal" if (institution_case or document_request) else "general",
                    "document_type": "cahier_des_charges" if document_request else "incident_report",
                    "requested_action": "prepare_document" if document_request else "collect_report",
                },
            }
        )

    def classify_heuristic(self, text: str, *, resolved_text: str | None = None) -> IntentResult:
        return self._engine.classify(text, resolved_text=resolved_text)

    def _merge(
        self,
        baseline: IntentResult,
        llm_data: dict[str, Any],
        fallback: bool,
    ) -> IntentResult:
        # Un provider heuristique ne doit jamais dégrader une classification
        # métier déjà déterminée par les règles locales. Il n'a pas la
        # connaissance réelle du catalogue B-Market.
        intent_type = (
            baseline.intent_type
            if fallback
            else str(llm_data.get("intent_type") or baseline.intent_type)
        )
        candidate_domain = str(
            llm_data.get("domain") or baseline.classified_domain
        ).strip().lower()
        known_domains = set(self._engine.domain_agents) | {
            "emergency", "medical", "commerce", "communication", "general",
        }
        domain = (
            baseline.classified_domain
            if fallback or candidate_domain not in known_domains
            else candidate_domain
        )
        risk_raw = str(llm_data.get("risk_level", baseline.risk_level.value)).upper()
        try:
            risk = RiskLevel[risk_raw]
        except KeyError:
            risk = baseline.risk_level

        # LLM enrichment may add context, but it must never downgrade a
        # locally detected safety level (e.g. CRITICAL incendie -> HIGH).
        risk_rank = {
            RiskLevel.LOW: 0,
            RiskLevel.MEDIUM: 1,
            RiskLevel.HIGH: 2,
            RiskLevel.CRITICAL: 3,
        }
        if risk_rank[risk] < risk_rank[baseline.risk_level]:
            risk = baseline.risk_level

        llm_conf = float(llm_data.get("confidence", baseline.confidence))
        confidence = baseline.confidence if fallback else max(baseline.confidence, llm_conf)

        metadata = dict(baseline.metadata)
        metadata["llm_enriched"] = True
        metadata["llm_fallback"] = fallback
        metadata["llm_reasoning"] = llm_data.get("reasoning")
        metadata["llm_entities"] = llm_data.get("entities", [])
        information_need = str(llm_data.get("information_need") or "none").strip().casefold()
        if information_need not in {"none", "knowledge", "memory", "capability"}:
            information_need = "none"
        metadata["information_need"] = information_need
        information_query = llm_data.get("information_query")
        if isinstance(information_query, str) and information_query.strip():
            metadata["information_query"] = information_query.strip()[:500]
        information_scope = str(llm_data.get("information_scope") or "none").strip().casefold()
        if information_scope in {"identity", "mission", "architecture", "governance", "runtime", "memory", "none"}:
            metadata["information_scope"] = information_scope
        conversation_answer = llm_data.get("conversation_answer")
        if isinstance(conversation_answer, str) and conversation_answer.strip():
            metadata["conversation_answer"] = conversation_answer.strip()
        clarification_answer = llm_data.get("clarification_answer")
        if isinstance(clarification_answer, str) and clarification_answer.strip():
            metadata["clarification_answer"] = clarification_answer.strip()
        metadata["case_lookup"] = bool(llm_data.get("case_lookup", False))
        target_data_scope = str(llm_data.get("target_data_scope") or "none").strip().casefold()
        if target_data_scope in {
            "none", "self", "authorized_shared", "other_person_private", "unspecified"
        }:
            metadata["target_data_scope"] = target_data_scope
        metadata["potential_safety_risk"] = bool(llm_data.get("potential_safety_risk", False))
        requested_action = llm_data.get("requested_action") or llm_data.get("action")
        missing_information = llm_data.get("missing_information", baseline.missing_information)
        if not isinstance(missing_information, list):
            missing_information = baseline.missing_information
        raw_action_requested = llm_data.get("action_requested")
        action_requested = (
            raw_action_requested
            if isinstance(raw_action_requested, bool)
            else baseline.action_requested
        ) or baseline.intent_type not in {"general_query", "clarification_required"}

        if fallback:
            # The heuristic provider is an explicit degraded mode used by
            # offline tests and local development. Preserve its registry
            # classification, but never use it when a real LLM answered.
            agents = list(baseline.required_agents)
            suggested_workflow = baseline.suggested_workflow
        else:
            raw_agents = llm_data.get("required_agents", [])
            agents = (
                [str(agent_id) for agent_id in raw_agents if str(agent_id).strip()]
                if isinstance(raw_agents, list)
                else []
            )
            suggested_workflow = llm_data.get("suggested_workflow")
            suggested_workflow = str(suggested_workflow).strip() if suggested_workflow else None

        return baseline.model_copy(
            update={
                "intent_type": intent_type,
                "classified_domain": domain,
                "risk_level": risk,
                "severity": self._engine._risk_to_severity(risk, domain),
                "confidence": min(confidence, 1.0),
                "action_requested": action_requested,
                "requested_action": str(requested_action) if requested_action else baseline.requested_action,
                "suggested_workflow": suggested_workflow,
                "missing_information": [str(item) for item in missing_information],
                "requires_confirmation": bool(llm_data.get("requires_confirmation", False)) or baseline.requires_confirmation,
                "required_agents": agents,
                "metadata": metadata,
            }
        )
