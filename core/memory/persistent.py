"""Mémoire persistante locale pour développement et tests reproductibles.

Le namespace est obligatoire pour éviter les fuites inter-utilisateurs. En production,
le même contrat peut être branché sur PostgreSQL/pgvector.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from core.memory.vector_store import VectorDocument, VectorSearchResult, _catalog_metadata, _cosine_distance
from core.intelligence.providers.heuristic import HeuristicEmbeddingProvider


class SQLiteVectorStore:
    """Store vectoriel local durable, sans dépendance externe obligatoire."""

    def __init__(self, path: str | Path = "data/tess_memory.sqlite3", dimension: int = 1536) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._embedder = HeuristicEmbeddingProvider(dimension)
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS memories (id TEXT PRIMARY KEY, namespace TEXT NOT NULL, content TEXT NOT NULL, vector TEXT NOT NULL, metadata TEXT NOT NULL)"
        )
        self._db.execute("CREATE INDEX IF NOT EXISTS memories_namespace_idx ON memories(namespace)")
        self._db.commit()

    async def upsert(self, document: VectorDocument) -> str:
        if not document.namespace or ":" not in document.namespace:
            raise ValueError("Le namespace mémoire doit être scoped, par exemple user:<id>")
        vector = await self._embedder.embed(document.content)
        self._db.execute(
            "INSERT INTO memories(id, namespace, content, vector, metadata) VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET namespace=excluded.namespace, content=excluded.content, vector=excluded.vector, metadata=excluded.metadata",
            (document.id, document.namespace, document.content, json.dumps(vector.vector), json.dumps(document.metadata)),
        )
        self._db.commit()
        return document.id

    async def search(self, query: str, *, namespace: str, top_k: int = 5, min_score: float = 0.0) -> list[VectorSearchResult]:
        if not namespace or ":" not in namespace:
            raise ValueError("Le namespace mémoire est obligatoire")
        query_vector = (await self._embedder.embed(query)).vector
        rows = self._db.execute("SELECT id, namespace, content, vector, metadata FROM memories WHERE namespace=?", (namespace,)).fetchall()
        results: list[VectorSearchResult] = []
        for item_id, item_namespace, content, raw_vector, raw_metadata in rows:
            distance = _cosine_distance(query_vector, json.loads(raw_vector))
            score = max(0.0, 1.0 - distance)
            if score >= min_score:
                results.append(VectorSearchResult(document=VectorDocument(id=item_id, content=content, namespace=item_namespace, metadata=json.loads(raw_metadata)), score=score, distance=distance))
        return sorted(results, key=lambda item: item.score, reverse=True)[:top_k]

    async def delete(self, document_id: str, *, namespace: str) -> bool:
        result = self._db.execute("DELETE FROM memories WHERE id=? AND namespace=?", (document_id, namespace))
        self._db.commit()
        return result.rowcount > 0

    async def count(self, *, namespace: str) -> int:
        return int(self._db.execute("SELECT COUNT(*) FROM memories WHERE namespace=?", (namespace,)).fetchone()[0])

    async def document_catalog(self, *, namespace: str, offset: int, limit: int) -> list[dict[str, Any]]:
        rows = self._db.execute(
            "SELECT metadata FROM memories WHERE namespace=? ORDER BY id", (namespace,)
        ).fetchall()
        documents = {}
        for (raw,) in rows:
            meta = json.loads(raw)
            if meta.get("document_id") and meta.get("knowledge_status") == "active":
                documents[str(meta["document_id"])] = _catalog_metadata(meta)
        return [documents[key] for key in sorted(documents)][offset:offset + limit]

    async def document_chunk(self, *, namespace: str, document_id: str, index: int) -> VectorDocument | None:
        rows = self._db.execute(
            "SELECT id, content, metadata FROM memories WHERE namespace=?", (namespace,)
        ).fetchall()
        for item_id, content, raw in rows:
            meta = json.loads(raw)
            if (meta.get("document_id") == document_id and meta.get("chunk_index") == index
                    and meta.get("knowledge_status") == "active"):
                return VectorDocument(id=item_id, namespace=namespace, content=content, metadata=meta)
        return None

    def close(self) -> None:
        self._db.close()
