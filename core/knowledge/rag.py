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
from core.knowledge.canonical import CanonicalKnowledgeStore, KnowledgeRecord
from core.database import db_manager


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
        self.canonical = CanonicalKnowledgeStore()

    async def ingest(self, *, tenant_id: str, source_id: str, content: str, source_type: str, citation: str, metadata: dict[str, Any] | None = None) -> str:
        return await self.store.upsert(VectorDocument(content=content, namespace=f"tenant:{tenant_id}", metadata={"source_id": source_id, "source_type": source_type, "citation": citation, **(metadata or {})}))

    async def ingest_canonical(self, record: KnowledgeRecord) -> str:
        """Persist a canonical record, then index exactly that version."""
        await self.canonical.save(record)
        namespace = (
            f"tenant:{record.tenant_id}"
            if record.visibility in {"tenant", "private"} and record.tenant_id
            else "knowledge:public"
        )
        content = record.content or str(record.value)
        return await self.store.upsert(
            VectorDocument(
                id=f"knowledge:{record.knowledge_id}:v{record.version}",
                namespace=namespace,
                content=content,
                metadata={
                    "source_id": record.knowledge_id,
                    "knowledge_id": record.knowledge_id,
                    "knowledge_version": record.version,
                    "knowledge_status": record.status.value,
                    "visibility": record.visibility,
                    "subject": record.subject,
                    "category": record.category,
                    "source": record.source,
                    "source_type": record.source_type,
                    "source_priority": record.source_priority,
                    "verification_status": record.verification_status.value,
                    "confidence": record.confidence,
                    "citation": record.source,
                    "evidence": record.evidence,
                },
            )
        )

    async def retrieve(self, *, tenant_id: str, query: str, top_k: int = 5) -> list[KnowledgeChunk]:
        tenant_results = await self.store.search(
            query, namespace=f"tenant:{tenant_id}", top_k=top_k, min_score=0.05
        )
        public_results = await self.store.search(
            query, namespace="knowledge:public", top_k=top_k, min_score=0.05
        )
        results = sorted(
            [
                result
                for result in [*tenant_results, *public_results]
                if result.document.metadata.get("knowledge_status", "active") == "active"
            ],
            key=lambda result: result.score,
            reverse=True,
        )[:top_k]
        canonical_ids = {
            str(result.document.metadata["knowledge_id"])
            for result in results
            if result.document.metadata.get("knowledge_id")
        }
        if canonical_ids and db_manager.is_connected:
            current = await self.canonical.current_for_ids(canonical_ids)
            reconciled: list[VectorSearchResult] = []
            records_by_group: dict[str, list[tuple[VectorSearchResult, KnowledgeRecord]]] = {}
            for result in results:
                knowledge_id = result.document.metadata.get("knowledge_id")
                if not knowledge_id:
                    reconciled.append(result)
                    continue
                record = current.get(str(knowledge_id))
                if record is None:
                    continue
                if int(result.document.metadata.get("knowledge_version", 0)) != record.version:
                    continue
                result.document.metadata.update(
                    {
                        "source": record.source,
                        "source_type": record.source_type,
                        "source_priority": record.source_priority,
                        "verification_status": record.verification_status.value,
                        "confidence": record.confidence,
                        "valid_from": record.valid_from,
                        "valid_until": record.valid_until,
                        "evidence": record.evidence,
                        "conflict_group": record.conflict_group,
                    }
                )
                reconciled.append(result)
                if record.conflict_group:
                    records_by_group.setdefault(record.conflict_group, []).append((result, record))
            for group_records in records_by_group.values():
                if len(group_records) < 2:
                    continue
                best_priority = min(record.source_priority for _, record in group_records)
                priority_winners = [
                    item for item in group_records
                    if item[1].source_priority == best_priority
                ]
                if len(priority_winners) == 1:
                    winner = priority_winners[0][0]
                    reconciled = [
                        result
                        for result in reconciled
                        if result.document.metadata.get("conflict_group") != winner.document.metadata.get("conflict_group")
                        or result is winner
                    ]
                else:
                    for result, _ in priority_winners:
                        result.document.metadata["conflict_status"] = "disputed"
            results = reconciled[:top_k]
        return [KnowledgeChunk(content=result.document.content, source_id=str(result.document.metadata.get("source_id", result.document.id)), source_type=str(result.document.metadata.get("source_type", "unknown")), citation=str(result.document.metadata.get("citation", "")), metadata={**result.document.metadata, "score": result.score}) for result in results]

    async def grounded_context(self, *, tenant_id: str, query: str, top_k: int = 5) -> dict[str, Any]:
        chunks = await self.retrieve(tenant_id=tenant_id, query=query, top_k=top_k)
        return {"context": "\n\n".join(chunk.content for chunk in chunks), "citations": [chunk.citation for chunk in chunks], "sources": [chunk.source_id for chunk in chunks]}
