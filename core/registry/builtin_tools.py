"""Outils locaux du Core, enregistrés avec leurs services métier réels."""

from __future__ import annotations

from typing import Any

from core.cases import CaseService, CaseStatus
from core.city.service import CityKnowledgeService
from core.knowledge.rag import RAGService
from core.registry.tool_registry import InMemoryToolRegistry
from core.tasks.followups import FollowUpService
from core.types.common import RiskLevel, ToolDefinition


def _result(data: dict[str, Any]) -> dict[str, Any]:
    return {"status": "SUCCESS", "verified": True, "mode": "LOCAL_CORE", "data": data}


def register_support_tools(
    registry: InMemoryToolRegistry,
    *,
    case_service: CaseService,
    followups: FollowUpService,
    rag: RAGService,
) -> int:
    """Connecte les capacités Support aux services injectés du bootstrap.

    Les handlers réutilisent les services propriétaires. Ils ne connaissent ni
    la base de données ni la configuration de transport et appliquent toujours
    le user_id validé par le Core.
    """

    async def create_case(
        user_id: str, params: dict[str, Any], context: dict[str, Any]
    ) -> dict[str, Any]:
        session_id = str(context.get("session_id") or "").strip()
        idempotency_key = str(
            context.get("idempotency_key") or params.get("idempotency_key") or ""
        ).strip()
        if not session_id:
            raise ValueError("Session serveur requise pour créer un dossier")
        if not idempotency_key:
            raise ValueError("Clé d'idempotence requise pour créer un dossier")
        existing = await case_service.find_by_dedupe(
            user_id=user_id,
            dedupe_key=idempotency_key,
            session_id=session_id,
        )
        if existing is not None:
            return _result({"case": existing.model_dump(mode="json")})
        case = await case_service.create_or_update(
            user_id=user_id,
            session_id=session_id,
            values={
                "type": "support",
                "domain": params["domain"],
                "title": params["title"],
                "description": params["description"],
                "draft_text": params["description"],
                "dedupe_key": idempotency_key,
            },
            event={"type": "SUPPORT_CASE_CREATED", "source": "support-agent"},
        )
        return _result({"case": case.model_dump(mode="json")})

    async def get_case(
        user_id: str, params: dict[str, Any], _context: dict[str, Any]
    ) -> dict[str, Any]:
        case = await case_service.get(params["case_id"], user_id)
        return _result({"case": case.model_dump(mode="json") if case else None})

    async def add_case_event(
        user_id: str, params: dict[str, Any], context: dict[str, Any]
    ) -> dict[str, Any]:
        idempotency_key = str(
            context.get("idempotency_key") or params.get("idempotency_key") or ""
        ).strip() or None
        case = await case_service.append_event(
            case_id=params["case_id"],
            user_id=user_id,
            event_type="USER_UPDATE",
            details=params["details"],
            idempotency_key=idempotency_key,
        )
        return _result({"case": case.model_dump(mode="json") if case else None})

    async def create_follow_up(
        user_id: str, params: dict[str, Any], context: dict[str, Any]
    ) -> dict[str, Any]:
        idempotency_key = str(context.get("idempotency_key") or "").strip()
        if not idempotency_key:
            raise ValueError("Clé d'idempotence de tâche requise pour créer un suivi")
        case = await case_service.get(params["case_id"], user_id)
        if case is None:
            return _result({"follow_up": None, "reason": "case_not_found"})
        follow_up = await followups.create(
            user_id=user_id,
            description=params["description"],
            case_id=case.case_id,
            session_id=case.session_id,
            watch_events=params.get("watch_events"),
            idempotency_key=idempotency_key,
        )
        return _result({"follow_up": follow_up.model_dump(mode="json")})

    async def search_knowledge(
        user_id: str, params: dict[str, Any], _context: dict[str, Any]
    ) -> dict[str, Any]:
        chunks = await rag.retrieve(
            tenant_id=user_id,
            query=params["query"],
            top_k=params.get("top_k", 5),
        )
        return _result({
            "chunks": [
                {
                    "content": chunk.content,
                    "source_id": chunk.source_id,
                    "source_type": chunk.source_type,
                    "citation": chunk.citation,
                    "metadata": chunk.metadata,
                }
                for chunk in chunks
            ]
        })

    definitions_and_handlers = [
        (
            ToolDefinition(
                tool_id="case.create",
                name="Créer un dossier Support",
                description=(
                    "Crée ou retrouve le dossier de l'utilisateur à partir d'une clé de tâche."
                ),
                agent_ids=["support-agent"],
                permissions=["case:create"],
                risk_level=RiskLevel.MEDIUM,
                input_schema={
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "minLength": 1, "maxLength": 200},
                        "description": {"type": "string", "minLength": 1, "maxLength": 4000},
                        "domain": {"type": "string", "minLength": 1, "maxLength": 80},
                        "idempotency_key": {"type": "string", "minLength": 1, "maxLength": 128},
                    },
                    "required": ["title", "description", "domain"],
                    "additionalProperties": False,
                },
                output_schema={"type": "object"},
                effects=["case:create"],
                idempotency_supported=False,
                verification_required=True,
            ),
            create_case,
        ),
        (
            ToolDefinition(
                tool_id="case.get",
                name="Consulter un dossier Support",
                description="Récupère un dossier uniquement s'il appartient à l'utilisateur courant.",
                agent_ids=["support-agent"],
                permissions=["case:read"],
                input_schema={
                    "type": "object",
                    "properties": {"case_id": {"type": "string", "minLength": 1, "maxLength": 128}},
                    "required": ["case_id"],
                    "additionalProperties": False,
                },
                output_schema={"type": "object"},
                effects=["case:read"],
                verification_required=True,
            ),
            get_case,
        ),
        (
            ToolDefinition(
                tool_id="case.add_event",
                name="Ajouter un événement au dossier",
                description="Ajoute une mise à jour horodatée au dossier de l'utilisateur.",
                agent_ids=["support-agent"],
                permissions=["case:update"],
                risk_level=RiskLevel.MEDIUM,
                input_schema={
                    "type": "object",
                    "properties": {
                        "case_id": {"type": "string", "minLength": 1, "maxLength": 128},
                        "details": {"type": "object"},
                        "idempotency_key": {"type": "string", "minLength": 1, "maxLength": 128},
                    },
                    "required": ["case_id", "details"],
                    "additionalProperties": False,
                },
                output_schema={"type": "object"},
                effects=["case:update"],
                idempotency_supported=True,
                verification_required=True,
            ),
            add_case_event,
        ),
        (
            ToolDefinition(
                tool_id="follow_up.create",
                name="Créer un suivi de dossier",
                description="Crée un suivi événementiel pour un dossier appartenant à l'utilisateur.",
                agent_ids=["support-agent"],
                permissions=["followups:create", "case:read"],
                risk_level=RiskLevel.MEDIUM,
                input_schema={
                    "type": "object",
                    "properties": {
                        "case_id": {"type": "string", "minLength": 1, "maxLength": 128},
                        "description": {"type": "string", "minLength": 1, "maxLength": 2000},
                        "watch_events": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["case_id", "description"],
                    "additionalProperties": False,
                },
                output_schema={"type": "object"},
                effects=["follow_up:create"],
                idempotency_supported=True,
                verification_required=True,
            ),
            create_follow_up,
        ),
        (
            ToolDefinition(
                tool_id="search_knowledge",
                name="Rechercher dans les connaissances autorisées",
                description="Recherche les extraits pertinents de la base documentaire accessible à l'utilisateur.",
                agent_ids=["support-agent"],
                permissions=["support:read"],
                input_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "minLength": 1, "maxLength": 2000},
                        "top_k": {"type": "integer", "minimum": 1, "maximum": 10},
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
                output_schema={"type": "object"},
                effects=["knowledge:read"],
                verification_required=True,
            ),
            search_knowledge,
        ),
    ]

    registered = 0
    for definition, handler in definitions_and_handlers:
        existing = registry.get(definition.tool_id)
        if existing is not None:
            if "support-agent" not in existing.agent_ids:
                raise ValueError(
                    f"Le tool {definition.tool_id} existe déjà sans autoriser SupportAgent"
                )
            # A previous bootstrap may already have installed these exact
            # service-bound definitions; preserve that instance.
            if any(item.definition.tool_id == definition.tool_id for item in registry.list_local_tools()):
                continue
            raise ValueError(f"Le tool {definition.tool_id} existe sans handler local")
        registry.register(definition, handler=handler)
        registered += 1
    return registered


def register_city_tools(
    registry: InMemoryToolRegistry,
    *,
    city: CityKnowledgeService,
    case_service: CaseService | None = None,
) -> int:
    """Branche la recherche de lieux sur le graphe territorial chargé.

    Le wrapper maps historique est remplacé ici par le service local afin que
    CityAgent ne puisse pas transformer une requête en coordonnées inventées.
    Les résultats gardent leur provenance et leur mode de connaissance.
    """

    async def search_place(
        _user_id: str, params: dict[str, Any], _context: dict[str, Any]
    ) -> dict[str, Any]:
        query = str(params["query"]).strip()
        results = city.search(query, node_type=params.get("node_type"))
        if not results:
            resolved = city.resolve(query)
            results = [resolved] if resolved is not None else []
        if not results:
            return {
                "status": "UNAVAILABLE",
                "verified": False,
                "mode": "LOCAL_CORE",
                "error_code": "NOT_FOUND_IN_LOCAL_KNOWLEDGE",
                "data": {
                    "query": query,
                    "knowledge_mode": city.snapshot()["knowledge_mode"],
                    "source_policy": city.snapshot()["source_policy"],
                },
            }
        snapshot = city.snapshot()
        return {
            "status": "SUCCESS",
            "verified": True,
            "mode": "LOCAL_CORE",
            "data": {
                "query": query,
                "places": [item.model_dump(mode="json") for item in results[:5]],
                "knowledge_mode": snapshot["knowledge_mode"],
                "source_policy": snapshot["source_policy"],
                "real_time": False,
                "provenance_note": (
                    "Résultat issu du graphe local TESS; la présence d'une fiche "
                    "ne certifie pas son actualité sur le terrain."
                ),
            },
        }

    definition = ToolDefinition(
        tool_id="search_place",
        name="Rechercher un lieu dans la connaissance territoriale locale",
        description=(
            "Recherche une fiche existante dans le graphe local TESS avec sa "
            "provenance; ne géocode pas et ne fournit pas de données temps réel."
        ),
        agent_ids=["city-agent"],
        permissions=["geo:read"],
        risk_level=RiskLevel.LOW,
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1, "maxLength": 200},
                "node_type": {
                    "type": "string",
                    "enum": ["place", "quarter", "landmark", "route", "institution", "business", "event"],
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        output_schema={"type": "object", "additionalProperties": True},
        required_inputs=["query"],
        effects=["geo:read"],
        verification_required=True,
    )
    registered = 0
    existing = registry.get("search_place")
    if existing is not None:
        local = any(item.definition.tool_id == "search_place" for item in registry.list_local_tools())
        if not local:
            registry.unregister("search_place")
            existing = None
    if existing is None:
        registry.register(definition, handler=search_place)
        registered += 1

    if case_service is not None:
        async def create_incident_draft(
            user_id: str, params: dict[str, Any], context: dict[str, Any]
        ) -> dict[str, Any]:
            session_id = str(context.get("session_id") or "").strip()
            idempotency_key = str(context.get("idempotency_key") or "").strip()
            if not session_id:
                raise ValueError("Session serveur requise pour préparer un signalement")
            if not idempotency_key:
                raise ValueError("Clé d'idempotence requise pour préparer un signalement")
            existing_case = await case_service.find_by_dedupe(
                user_id=user_id,
                dedupe_key=idempotency_key,
                session_id=session_id,
            )
            if existing_case is not None:
                return _result({
                    "case": existing_case.model_dump(mode="json"),
                    "submission_status": "NOT_SENT",
                })
            case = await case_service.create_or_update(
                user_id=user_id,
                session_id=session_id,
                values={
                    "type": "incident",
                    "domain": "city",
                    "category": params["incident_type"],
                    "priority": params.get("priority", "P2"),
                    "title": params["title"],
                    "description": params["description"],
                    "location": params["location"],
                    "danger_immediate": params.get("danger_immediate"),
                    "status": CaseStatus.DRAFT,
                    "submission_status": "NOT_SENT",
                    "dedupe_key": idempotency_key,
                },
                event={"type": "CITY_INCIDENT_DRAFT_CREATED", "source": "city-agent"},
            )
            return _result({
                "case": case.model_dump(mode="json"),
                "submission_status": "NOT_SENT",
            })

        draft_definition = ToolDefinition(
            tool_id="city.report_draft",
            name="Préparer un brouillon de signalement urbain",
            description=(
                "Enregistre un brouillon privé et appartenant à l'utilisateur. "
                "Ne transmet rien à un service externe."
            ),
            agent_ids=["city-agent"],
            permissions=["case:create", "incident:create"],
            risk_level=RiskLevel.MEDIUM,
            input_schema={
                "type": "object",
                "properties": {
                    "incident_type": {"type": "string", "minLength": 1, "maxLength": 80},
                    "title": {"type": "string", "minLength": 1, "maxLength": 200},
                    "description": {"type": "string", "minLength": 1, "maxLength": 4000},
                    "location": {"type": "string", "minLength": 1, "maxLength": 300},
                    "priority": {"type": "string", "enum": ["P1", "P2", "P3", "P4"]},
                    "danger_immediate": {"type": "boolean"},
                },
                "required": ["incident_type", "title", "description", "location"],
                "additionalProperties": False,
            },
            output_schema={"type": "object", "additionalProperties": True},
            required_inputs=["incident_type", "title", "description", "location"],
            effects=["case:create"],
            idempotency_supported=True,
            verification_required=True,
        )
        if registry.get(draft_definition.tool_id) is None:
            registry.register(draft_definition, handler=create_incident_draft)
            registered += 1

    return registered


__all__ = ["register_city_tools", "register_support_tools"]
