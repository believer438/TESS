"""Recherche RAG contrôlée — lecture tenant-scoped avec provenance."""

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from core.api.dependencies import UserDep
from core.intelligence.config import get_ai_settings
from core.knowledge.canonical import CanonicalKnowledgeStore

router = APIRouter()


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)


class KnowledgeSearchResponse(BaseModel):
    query: str
    chunks: list[dict]
    source_policy: str = "tenant_scoped_verified_index"


class RuntimeKnowledgeResponse(BaseModel):
    source_policy: str = "runtime_authoritative"
    provider: str
    configured_model: str
    effective_provider: str
    vector_backend: str
    agents_registered: int
    tools_registered: int
    workflows_registered: int


class KnowledgeHistoryResponse(BaseModel):
    knowledge_id: str
    versions: list[dict]


@router.post("/search", response_model=KnowledgeSearchResponse)
async def search_knowledge(
    body: KnowledgeSearchRequest, request: Request, user: UserDep
) -> KnowledgeSearchResponse:
    rag = getattr(request.app.state.tess, "rag", None)
    if rag is None:
        raise HTTPException(status_code=503, detail="Recherche RAG indisponible")
    try:
        chunks = await rag.retrieve(
            tenant_id=user.user_id,
            query=body.query,
            top_k=body.top_k,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Index de connaissances temporairement indisponible",
        ) from exc
    return KnowledgeSearchResponse(
        query=body.query,
        chunks=[
            {
                "content": chunk.content,
                "source_id": chunk.source_id,
                "source_type": chunk.source_type,
                "citation": chunk.citation,
                "metadata": chunk.metadata,
            }
            for chunk in chunks
        ],
    )


@router.get("/current-state", response_model=RuntimeKnowledgeResponse)
async def current_knowledge_state(request: Request, user: UserDep) -> RuntimeKnowledgeResponse:
    """Return current runtime facts instead of reading them from old RAG text."""
    del user
    ai = get_ai_settings()
    platform = getattr(request.app.state.tess, "bootstrap", None)
    agent_registry = getattr(platform, "agent_registry", None)
    tool_registry = getattr(platform, "tool_registry", None)
    workflow_engine = getattr(platform, "workflow_engine", None)
    agents = agent_registry.list_definitions() if agent_registry is not None else []
    tools = tool_registry.list() if tool_registry is not None else []
    workflows = workflow_engine.list_workflows() if workflow_engine is not None else []
    return RuntimeKnowledgeResponse(
        provider=ai.ai_provider.value,
        configured_model=(
            ai.openrouter_model
            if ai.ai_provider.value == "openrouter"
            else ai.ai_model
        ),
        effective_provider=ai.effective_provider().value,
        vector_backend=ai.vector_backend.value,
        agents_registered=len(agents),
        tools_registered=len(tools),
        workflows_registered=len(workflows),
    )


@router.get("/history/{knowledge_id}", response_model=KnowledgeHistoryResponse)
async def knowledge_history(
    knowledge_id: str, request: Request, user: UserDep
) -> KnowledgeHistoryResponse:
    """Expose version history with provenance, never only the latest chunk."""
    del user
    if not getattr(request.app.state.tess, "db_available", False):
        raise HTTPException(status_code=503, detail="Historique canonique indisponible")
    try:
        versions = await CanonicalKnowledgeStore().list_versions(knowledge_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Historique canonique indisponible") from exc
    return KnowledgeHistoryResponse(
        knowledge_id=knowledge_id,
        versions=[record.model_dump(mode="json") for record in versions],
    )


__all__ = ["router"]
