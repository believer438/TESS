"""Recherche RAG contrôlée — lecture tenant-scoped avec provenance."""

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from core.api.dependencies import UserDep

router = APIRouter()


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)


class KnowledgeSearchResponse(BaseModel):
    query: str
    chunks: list[dict]
    source_policy: str = "tenant_scoped_verified_index"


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


__all__ = ["router"]
