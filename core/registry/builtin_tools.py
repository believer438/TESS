"""Outils locaux du Core, enregistrés avec leurs services métier réels."""

from __future__ import annotations

from typing import Any

from core.cases import CaseService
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


__all__ = ["register_support_tools"]
