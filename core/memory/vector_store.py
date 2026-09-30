"""Vector Memory — recherche sémantique Phase 0 (in-memory) / pgvector."""

from __future__ import annotations

import logging
import math
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from core.intelligence.config import VectorBackend, get_ai_settings
from core.intelligence.factory import create_embedding_provider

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


@dataclass
class _StoredVector:
    document: VectorDocument
    vector: list[float]


class InMemoryVectorStore(VectorStore):
    """Store vectoriel en mémoire — Phase 0."""

    def __init__(self) -> None:
        self._items: dict[str, _StoredVector] = {}
        self._embedder = create_embedding_provider()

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
        return scored[:top_k]

    async def delete(self, document_id: str) -> bool:
        if document_id in self._items:
            del self._items[document_id]
            return True
        return False

    async def count(self, namespace: str | None = None) -> int:
        if namespace is None:
            return len(self._items)
        return sum(1 for s in self._items.values() if s.document.namespace == namespace)


class PgVectorStore(VectorStore):
    """
    Stub pgvector — nécessite extension PostgreSQL + table migrée.
    Phase ultérieure: asyncpg + pgvector.
    """

    def __init__(self, table_name: str = "tess_embeddings") -> None:
        self._table = table_name
        self._fallback = InMemoryVectorStore()
        self._ready = False

    async def _ensure_ready(self) -> None:
        if self._ready:
            return
        logger.info(
            "PgVectorStore stub — fallback in-memory (table=%s, migration Phase 1+)",
            self._table,
        )
        self._ready = True

    async def upsert(self, document: VectorDocument) -> str:
        await self._ensure_ready()
        return await self._fallback.upsert(document)

    async def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        namespace: str | None = None,
        min_score: float = 0.0,
    ) -> list[VectorSearchResult]:
        await self._ensure_ready()
        return await self._fallback.search(
            query, top_k=top_k, namespace=namespace, min_score=min_score
        )

    async def delete(self, document_id: str) -> bool:
        await self._ensure_ready()
        return await self._fallback.delete(document_id)

    async def count(self, namespace: str | None = None) -> int:
        await self._ensure_ready()
        return await self._fallback.count(namespace)


def create_vector_store() -> VectorStore:
    settings = get_ai_settings()
    if settings.vector_backend == VectorBackend.PGVECTOR:
        return PgVectorStore(table_name=settings.vector_pg_table)
    return InMemoryVectorStore()


def _cosine_distance(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        min_len = min(len(a), len(b))
        a, b = a[:min_len], b[:min_len]
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm_a = math.sqrt(sum(x * x for x in a)) or 1.0
    norm_b = math.sqrt(sum(x * x for x in b)) or 1.0
    similarity = dot / (norm_a * norm_b)
    return 1.0 - similarity
