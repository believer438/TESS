"""Vector Memory — recherche sémantique Phase 0 (in-memory) / pgvector."""

from __future__ import annotations

import logging
import math
import json
import re
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import text

from core.database import db_manager
from core.intelligence.config import VectorBackend, get_ai_settings
from core.intelligence.factory import create_embedding_provider
from core.intelligence.factory import create_reranker
from core.intelligence.types import RerankCandidate

logger = logging.getLogger(__name__)


class VectorDocument(BaseModel):
    id: str = Field(default_factory=lambda: f"vec_{uuid.uuid4().hex[:12]}")
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    namespace: str = "default"


class VectorSearchResult(BaseModel):
    document: VectorDocument
    score: float = Field(ge=0.0, le=1.0)
    distance: float


def _catalog_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Vue documentaire compacte destinée au catalogue."""
    result = {
        key: metadata[key]
        for key in ("document_id", "title", "citation", "source_type", "document_version", "chunk_count")
        if key in metadata and isinstance(metadata[key], (str, int))
    }
    return result


class VectorStore(ABC):
    """Contrat store vectoriel — pgvector ou in-memory."""

    @abstractmethod
    async def upsert(self, document: VectorDocument) -> str:
        raise NotImplementedError

    @abstractmethod
    async def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        namespace: str | None = None,
        min_score: float = 0.0,
    ) -> list[VectorSearchResult]:
        raise NotImplementedError

    @abstractmethod
    async def delete(self, document_id: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def count(self, namespace: str | None = None) -> int:
        raise NotImplementedError

    async def document_catalog(self, *, namespace: str, offset: int, limit: int) -> list[dict[str, Any]]:
        """Retourne les métadonnées des documents, sans leur contenu."""
        raise NotImplementedError

    async def document_chunk(self, *, namespace: str, document_id: str, index: int) -> VectorDocument | None:
        raise NotImplementedError


@dataclass
class _StoredVector:
    document: VectorDocument
    vector: list[float]


class InMemoryVectorStore(VectorStore):
    """Store vectoriel en mémoire — Phase 0."""

    def __init__(self) -> None:
        self._items: dict[str, _StoredVector] = {}
        self._embedder = create_embedding_provider()
        self._reranker = create_reranker()

    async def upsert(self, document: VectorDocument) -> str:
        embedding = await self._embedder.embed(document.content)
        self._items[document.id] = _StoredVector(document=document, vector=embedding.vector)
        return document.id

    async def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        namespace: str | None = None,
        min_score: float = 0.0,
    ) -> list[VectorSearchResult]:
        if not self._items:
            return []

        query_vec = (await self._embedder.embed(query)).vector
        scored: list[VectorSearchResult] = []

        for stored in self._items.values():
            if namespace and stored.document.namespace != namespace:
                continue
            distance = _cosine_distance(query_vec, stored.vector)
            score = max(0.0, 1.0 - distance)
            if score >= min_score:
                scored.append(
                    VectorSearchResult(document=stored.document, score=score, distance=distance)
                )

        scored.sort(key=lambda r: r.score, reverse=True)
        return await _rerank_results(self._reranker, query, scored, top_k=top_k)

    async def delete(self, document_id: str) -> bool:
        if document_id in self._items:
            del self._items[document_id]
            return True
        return False

    async def delete_document(self, document_id: str, *, namespace: str | None = None) -> int:
        """Delete all versioned chunks belonging to one source document."""
        ids = [
            item_id
            for item_id, stored in self._items.items()
            if stored.document.metadata.get("document_id") == document_id
            and (namespace is None or stored.document.namespace == namespace)
        ]
        for item_id in ids:
            self._items.pop(item_id, None)
        return len(ids)

    async def count(self, namespace: str | None = None) -> int:
        if namespace is None:
            return len(self._items)
        return sum(1 for s in self._items.values() if s.document.namespace == namespace)

    async def document_catalog(self, *, namespace: str, offset: int, limit: int) -> list[dict[str, Any]]:
        documents = {}
        for stored in self._items.values():
            meta = stored.document.metadata
            if stored.document.namespace == namespace and meta.get("document_id") and meta.get("knowledge_status") == "active":
                documents[str(meta["document_id"])] = _catalog_metadata(meta)
        return [documents[key] for key in sorted(documents)][offset:offset + limit]

    async def document_chunk(self, *, namespace: str, document_id: str, index: int) -> VectorDocument | None:
        for stored in self._items.values():
            doc = stored.document
            if (doc.namespace == namespace and doc.metadata.get("document_id") == document_id
                    and doc.metadata.get("chunk_index") == index
                    and doc.metadata.get("knowledge_status") == "active"):
                return doc
        return None


class PgVectorStore(VectorStore):
    """Persistent Supabase pgvector store.

    The application owns the database connection and the migration owns the
    table/index.  There is deliberately no silent in-memory fallback here:
    when production is configured for pgvector, an unavailable database is an
    explicit infrastructure error rather than a misleading successful write.
    """

    def __init__(self, table_name: str = "tess_embeddings", dimension: int | None = None) -> None:
        if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", table_name):
            raise ValueError("Nom de table vectorielle invalide")
        self._table = f"core.{table_name}"
        self._dimension = dimension or get_ai_settings().vector_dimension
        self._embedder = create_embedding_provider()
        self._reranker = create_reranker()
        self._ready = False

    async def _ensure_ready(self) -> None:
        if self._ready:
            return
        if not db_manager.is_connected:
            raise RuntimeError("PostgreSQL requis pour le backend pgvector mais non connecté")
        async with db_manager.session() as session:
            result = await session.execute(
                text(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema = 'core' AND table_name = :table"
                ),
                {"table": self._table.split(".", 1)[1]},
            )
            if result.scalar_one_or_none() != 1:
                raise RuntimeError(f"Table pgvector absente: {self._table}")
        self._ready = True

    async def upsert(self, document: VectorDocument) -> str:
        await self._ensure_ready()
        embedding = (await self._embedder.embed(document.content)).vector
        if len(embedding) != self._dimension:
            raise ValueError(
                f"Dimension embedding invalide: {len(embedding)} au lieu de {self._dimension}"
            )
        vector_literal = _vector_literal(embedding)
        async with db_manager.session() as session:
            await session.execute(
                text(
                    f"""INSERT INTO {self._table}
                    (id, namespace, content, embedding, metadata,
                     knowledge_id, knowledge_version, knowledge_status)
                    VALUES (:id, :namespace, :content, CAST(:embedding AS vector),
                     CAST(:metadata AS jsonb), :knowledge_id, :knowledge_version,
                     :knowledge_status)
                    ON CONFLICT (id) DO UPDATE SET
                      namespace = EXCLUDED.namespace,
                      content = EXCLUDED.content,
                      embedding = EXCLUDED.embedding,
                      metadata = EXCLUDED.metadata,
                      knowledge_id = EXCLUDED.knowledge_id,
                      knowledge_version = EXCLUDED.knowledge_version,
                      knowledge_status = EXCLUDED.knowledge_status,
                      updated_at = now()"""
                ),
                {
                    "id": document.id,
                    "namespace": document.namespace,
                    "content": document.content,
                    "embedding": vector_literal,
                    "metadata": json.dumps(document.metadata, ensure_ascii=False),
                    "knowledge_id": document.metadata.get("knowledge_id"),
                    "knowledge_version": document.metadata.get("knowledge_version"),
                    "knowledge_status": document.metadata.get("knowledge_status", "active"),
                },
            )
        return document.id

    async def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        namespace: str | None = None,
        min_score: float = 0.0,
    ) -> list[VectorSearchResult]:
        await self._ensure_ready()
        query_vector = (await self._embedder.embed(query)).vector
        if len(query_vector) != self._dimension:
            raise ValueError(
                f"Dimension embedding invalide: {len(query_vector)} au lieu de {self._dimension}"
            )
        clauses = [
            "(1 - (embedding <=> CAST(:query_embedding AS vector))) >= :min_score"
        ]
        params: dict[str, Any] = {
            "query_embedding": _vector_literal(query_vector),
            "top_k": max(1, min(top_k, 100)),
            "min_score": min_score,
        }
        if namespace:
            clauses.append("namespace = :namespace")
            params["namespace"] = namespace
        where = f"WHERE {' AND '.join(clauses)}"
        async with db_manager.session() as session:
            rows = (
                await session.execute(
                    text(
                        f"""SELECT id, namespace, content, metadata,
                        knowledge_id, knowledge_version, knowledge_status,
                        (embedding <=> CAST(:query_embedding AS vector)) AS distance
                        FROM {self._table}
                        {where}
                        ORDER BY embedding <=> CAST(:query_embedding AS vector)
                        LIMIT :top_k"""
                    ),
                    params,
                )
            ).mappings().all()
        results = [
            VectorSearchResult(
                document=VectorDocument(
                    id=str(row["id"]),
                    namespace=str(row["namespace"]),
                    content=str(row["content"]),
                    metadata={
                        **(row["metadata"] or {}),
                        **({"knowledge_id": row["knowledge_id"]} if row["knowledge_id"] else {}),
                        **({"knowledge_version": row["knowledge_version"]} if row["knowledge_version"] else {}),
                        "knowledge_status": row["knowledge_status"],
                    },
                ),
                score=max(0.0, min(1.0, 1.0 - float(row["distance"]))),
                distance=float(row["distance"]),
            )
            for row in rows
        ]
        return await _rerank_results(self._reranker, query, results, top_k=top_k)

    async def document_catalog(self, *, namespace: str, offset: int, limit: int) -> list[dict[str, Any]]:
        await self._ensure_ready()
        async with db_manager.session() as session:
            rows = (await session.execute(
                text(f"""SELECT DISTINCT ON (metadata->>'document_id') metadata
                    FROM {self._table} WHERE namespace = :namespace
                    AND knowledge_status = 'active' AND metadata ? 'document_id'
                    ORDER BY metadata->>'document_id', updated_at DESC
                    LIMIT :limit OFFSET :offset"""),
                {"namespace": namespace, "limit": limit, "offset": offset},
            )).scalars().all()
        return [_catalog_metadata(row) for row in rows]

    async def document_chunk(self, *, namespace: str, document_id: str, index: int) -> VectorDocument | None:
        await self._ensure_ready()
        async with db_manager.session() as session:
            row = (await session.execute(
                text(f"""SELECT id, namespace, content, metadata FROM {self._table}
                    WHERE namespace = :namespace AND knowledge_status = 'active'
                    AND metadata->>'document_id' = :document_id
                    AND metadata->>'chunk_index' = :chunk_index
                    ORDER BY updated_at DESC LIMIT 1"""),
                {"namespace": namespace, "document_id": document_id, "chunk_index": str(index)},
            )).mappings().first()
        return VectorDocument(**row) if row else None

    async def delete(self, document_id: str) -> bool:
        await self._ensure_ready()
        async with db_manager.session() as session:
            result = await session.execute(
                text(f"DELETE FROM {self._table} WHERE id = :id"),
                {"id": document_id},
            )
        return result.rowcount > 0

    async def delete_document(self, document_id: str, *, namespace: str | None = None) -> int:
        await self._ensure_ready()
        clauses = ["metadata ->> 'document_id' = :document_id"]
        params: dict[str, Any] = {"document_id": document_id}
        if namespace is not None:
            clauses.append("namespace = :namespace")
            params["namespace"] = namespace
        async with db_manager.session() as session:
            result = await session.execute(
                text(f"DELETE FROM {self._table} WHERE {' AND '.join(clauses)}"),
                params,
            )
        return int(result.rowcount or 0)

    async def count(self, namespace: str | None = None) -> int:
        await self._ensure_ready()
        query = f"SELECT count(*) FROM {self._table}"
        params: dict[str, Any] = {}
        if namespace:
            query += " WHERE namespace = :namespace"
            params["namespace"] = namespace
        async with db_manager.session() as session:
            result = await session.execute(text(query), params)
        return int(result.scalar_one())


def create_vector_store() -> VectorStore:
    settings = get_ai_settings()
    if settings.vector_backend == VectorBackend.PGVECTOR:
        return PgVectorStore(table_name=settings.vector_pg_table)
    return InMemoryVectorStore()


def _vector_literal(vector: list[float]) -> str:
    """Encode a finite vector for a typed PostgreSQL ``vector`` parameter."""
    if not vector or any(not math.isfinite(float(value)) for value in vector):
        raise ValueError("Embedding vide ou non fini")
    return "[" + ",".join(format(float(value), ".9g") for value in vector) + "]"


async def _rerank_results(reranker: Any, query: str, results: list[VectorSearchResult], *, top_k: int) -> list[VectorSearchResult]:
    candidates = [
        RerankCandidate(
            candidate_id=result.document.id,
            content=result.document.content[:4000],
            score=result.score,
        )
        for result in results[:max(top_k * 4, 20)]
    ]
    ranked = await reranker.rerank(query, candidates, top_k=top_k)
    by_id = {result.document.id: result for result in results}
    return [
        by_id[item.candidate_id].model_copy(update={"score": item.score})
        for item in ranked
        if item.candidate_id in by_id
    ]


def _cosine_distance(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        min_len = min(len(a), len(b))
        a, b = a[:min_len], b[:min_len]
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm_a = math.sqrt(sum(x * x for x in a)) or 1.0
    norm_b = math.sqrt(sum(x * x for x in b)) or 1.0
    similarity = dot / (norm_a * norm_b)
    return 1.0 - similarity
