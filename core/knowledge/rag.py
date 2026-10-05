"""RAG applicatif avec provenance, tenant isolation et injection contrôlée."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.memory.vector_store import (
    VectorDocument,
    VectorSearchResult,
    VectorStore,
    create_vector_store,
)


@dataclass(frozen=True, slots=True)
class KnowledgeChunk:
    content: str
    source_id: str
    source_type: str
    citation: str
    metadata: dict[str, Any]


class RAGService:
    def __init__(self, store: VectorStore | Any | None = None) -> None:
        # Production follows the configured TESS vector backend (Supabase
        # pgvector in the live environment). Tests and explicit local tools can
        # still inject SQLiteVectorStore/InMemoryVectorStore through the same
        # contract; the default must never silently choose SQLite.
        self.store = store or create_vector_store()

    async def ingest(self, *, tenant_id: str, source_id: str, content: str, source_type: str, citation: str, metadata: dict[str, Any] | None = None) -> str:
        return await self.store.upsert(VectorDocument(content=content, namespace=f"tenant:{tenant_id}", metadata={"source_id": source_id, "source_type": source_type, "citation": citation, **(metadata or {})}))

    async def retrieve(self, *, tenant_id: str, query: str, top_k: int = 5) -> list[KnowledgeChunk]:
        results: list[VectorSearchResult] = await self.store.search(query, namespace=f"tenant:{tenant_id}", top_k=top_k, min_score=0.05)
        return [KnowledgeChunk(content=result.document.content, source_id=str(result.document.metadata.get("source_id", result.document.id)), source_type=str(result.document.metadata.get("source_type", "unknown")), citation=str(result.document.metadata.get("citation", "")), metadata={**result.document.metadata, "score": result.score}) for result in results]

    async def grounded_context(self, *, tenant_id: str, query: str, top_k: int = 5) -> dict[str, Any]:
        chunks = await self.retrieve(tenant_id=tenant_id, query=query, top_k=top_k)
        return {"context": "\n\n".join(chunk.content for chunk in chunks), "citations": [chunk.citation for chunk in chunks], "sources": [chunk.source_id for chunk in chunks]}
