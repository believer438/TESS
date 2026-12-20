"""RAG applicatif avec provenance, tenant isolation et injection contrôlée."""

from __future__ import annotations

from dataclasses import dataclass
import json
from io import BytesIO
import re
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


@dataclass(frozen=True, slots=True)
class IngestedDocument:
    """Résultat vérifiable d'une ingestion document découpée."""

    document_id: str
    chunk_ids: tuple[str, ...]
    chunk_count: int


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    """Text extrait sans interprétation ni instruction exécutable."""

    text: str
    media_type: str
    extraction_method: str


def extract_document_text(
    content: str | bytes,
    *,
    media_type: str | None = None,
    filename: str | None = None,
) -> ExtractedDocument:
    """Extract supported document text before provider-independent chunking."""
    resolved_type = (media_type or "").split(";", 1)[0].casefold().strip()
    suffix = (filename or "").casefold().rsplit(".", 1)[-1] if filename and "." in filename else ""
    if not resolved_type:
        resolved_type = {"html": "text/html", "htm": "text/html", "json": "application/json", "pdf": "application/pdf"}.get(suffix, "text/plain")
    if resolved_type == "application/pdf":
        try:
            from pypdf import PdfReader  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("Extraction PDF indisponible: installez pypdf") from exc
        reader = PdfReader(BytesIO(content if isinstance(content, bytes) else content.encode()))
        return ExtractedDocument(
            text="\n".join(page.extract_text() or "" for page in reader.pages),
            media_type=resolved_type,
            extraction_method="pypdf",
        )
    text = content.decode("utf-8", errors="replace") if isinstance(content, bytes) else str(content)
    if resolved_type in {"text/html", "application/xhtml+xml"}:
        text = re.sub(r"<script\b[^>]*>.*?</script>", " ", text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r"<[^>]+>", " ", text)
        return ExtractedDocument(text=text, media_type=resolved_type, extraction_method="html_text")
    if resolved_type == "application/json":
        try:
            text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
        except json.JSONDecodeError:
            pass
        return ExtractedDocument(text=text, media_type=resolved_type, extraction_method="json_text")
    return ExtractedDocument(text=text, media_type=resolved_type, extraction_method="plain_text")


def chunk_document_text(
    content: str,
    *,
    max_chars: int = 1400,
    overlap_chars: int = 160,
) -> list[tuple[str, int, int]]:
    """Découpe un document texte en fenêtres bornées avec provenance locale.

    Le découpage est indépendant du fournisseur LLM et de l'embedder. Il
    privilégie les fins de paragraphe/phrase, tout en garantissant une taille
    maximale et une progression monotone pour les documents sans ponctuation.
    """
    if max_chars < 64:
        raise ValueError("max_chars doit être au moins 64")
    if overlap_chars < 0 or overlap_chars >= max_chars:
        raise ValueError("overlap_chars doit être positif et inférieur à max_chars")
    normalized = re.sub(r"\s+", " ", str(content or "")).strip()
    if not normalized:
        return []
    chunks: list[tuple[str, int, int]] = []
    start = 0
    length = len(normalized)
    while start < length:
        hard_end = min(length, start + max_chars)
        end = hard_end
        if hard_end < length:
            boundary = max(
                normalized.rfind(". ", start + 64, hard_end),
                normalized.rfind("; ", start + 64, hard_end),
                normalized.rfind(", ", start + 64, hard_end),
                normalized.rfind(" ", start + 64, hard_end),
            )
            if boundary > start:
                end = boundary + 1
        text = normalized[start:end].strip()
        if text:
            actual_start = start
            actual_end = start + len(text)
            chunks.append((text, actual_start, actual_end))
        if end >= length:
            break
        next_start = max(start + 1, end - overlap_chars)
        start = next_start
    return chunks


def document_sections(text: str, chunks: list[tuple[str, int, int]]) -> list[dict[str, Any]]:
    """Associe les titres Markdown aux extraits qui les contiennent."""
    sections = []
    for match in re.finditer(r"(?m)^[ \t]{0,3}#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$", text):
        position = len(re.sub(r"\s+", " ", text[:match.start()]).strip())
        index = next((i for i, (_, start, end) in enumerate(chunks) if end > position), None)
        if index is not None:
            sections.append({"title": match.group(1).strip()[:160], "chunk_index": index})
        if len(sections) >= 80:
            break
    return sections


class RAGService:
    def __init__(self, store: VectorStore | Any | None = None) -> None:
        # Production follows the configured TESS vector backend (Supabase
        # pgvector in the live environment). Tests and explicit local tools can
        # still inject SQLiteVectorStore/InMemoryVectorStore through the same
        # contract; the default must never silently choose SQLite.
        self.store = store or create_vector_store()
        self.canonical = CanonicalKnowledgeStore()

    async def document_view(self, *, tenant_id: str, request: dict[str, Any]) -> dict[str, Any]:
        """Consulte un catalogue ou un seul extrait documentaire à la demande."""
        if not tenant_id:
            return {"status": "unavailable"}
        namespace = f"tenant:{tenant_id}"
        if request.get("catalog") is True:
            offset = request.get("offset", 0)
            if type(offset) is not int or not 0 <= offset <= 100_000:
                return {"status": "needs_scope"}
            rows = await self.store.document_catalog(namespace=namespace, offset=offset, limit=11)
            return {"status": "available", "catalog": rows[:10],
                    "next_offset": offset + 10 if len(rows) > 10 else None}
        document_id = request.get("document_id")
        if request.get("sections") is True:
            offset = request.get("offset", 0)
            if (not isinstance(document_id, str) or not document_id or len(document_id) > 255
                    or type(offset) is not int or offset < 0):
                return {"status": "needs_scope"}
            first = await self.store.document_chunk(namespace=namespace, document_id=document_id, index=0)
            if first is None:
                return {"status": "unavailable"}
            sections = first.metadata.get("sections", [])
            sections = sections if isinstance(sections, list) else []
            return {"status": "available", "document_id": document_id, "sections": sections[offset:offset + 20],
                    "next_offset": offset + 20 if len(sections) > offset + 20 else None}
        index = request.get("chunk_index")
        if not isinstance(document_id, str) or not document_id or len(document_id) > 255 or type(index) is not int or index < 0:
            return {"status": "needs_scope"}
        doc = await self.store.document_chunk(namespace=namespace, document_id=document_id, index=index)
        if doc is None:
            return {"status": "unavailable"}
        return {"status": "available", "excerpt": {
            "content": doc.content[:2000],
            "metadata": {key: doc.metadata[key] for key in (
                "document_id", "chunk_index", "document_version", "citation", "verification_status"
            ) if key in doc.metadata},
        }}

    async def ingest(self, *, tenant_id: str, source_id: str, content: str, source_type: str, citation: str, metadata: dict[str, Any] | None = None) -> str:
        return await self.store.upsert(VectorDocument(content=content, namespace=f"tenant:{tenant_id}", metadata={"source_id": source_id, "source_type": source_type, "citation": citation, **(metadata or {})}))

    async def ingest_document(
        self,
        *,
        tenant_id: str,
        document_id: str,
        content: str | bytes,
        source_type: str,
        citation: str,
        metadata: dict[str, Any] | None = None,
        media_type: str | None = None,
        filename: str | None = None,
        version: int = 1,
        max_chars: int = 1400,
        overlap_chars: int = 160,
    ) -> IngestedDocument:
        """Ingère un document texte en chunks traçables dans un namespace.

        Chaque embedding conserve l'identité du document, son index, ses
        offsets, sa source et les métadonnées de version fournies par l'appelant.
        L'absence de contenu est un résultat vide explicite, jamais une écriture
        de texte inventé.
        """
        if not tenant_id.strip():
            raise ValueError("tenant_id requis pour l'ingestion")
        if not document_id.strip():
            raise ValueError("document_id requis pour l'ingestion")
        if version < 1:
            raise ValueError("document version must be positive")
        extracted = extract_document_text(content, media_type=media_type, filename=filename)
        chunks = chunk_document_text(
            extracted.text,
            max_chars=max_chars,
            overlap_chars=overlap_chars,
        )
        chunk_ids: list[str] = []
        reserved_metadata = {
            "source_id", "document_id", "source_type", "citation",
            "knowledge_status", "chunk_index", "chunk_count",
            "char_start", "char_end", "document_version",
            "extraction_method", "media_type",
            "sections",
        }
        extra_metadata = {
            key: value
            for key, value in (metadata or {}).items()
            if key not in reserved_metadata
        }
        base_metadata = {
            **extra_metadata,
            "source_id": document_id,
            "document_id": document_id,
            "source_type": source_type,
            "citation": citation,
            "knowledge_status": "active",
            "document_version": version,
            "extraction_method": extracted.extraction_method,
            "media_type": extracted.media_type,
        }
        sections = document_sections(extracted.text, chunks)
        delete_document = getattr(self.store, "delete_document", None)
        if callable(delete_document):
            await delete_document(document_id, namespace=f"tenant:{tenant_id}")
        for index, (chunk, start, end) in enumerate(chunks):
            chunk_id = f"document:{document_id}:chunk:{index}"
            chunk_ids.append(
                await self.store.upsert(
                    VectorDocument(
                        id=chunk_id,
                        content=chunk,
                        namespace=f"tenant:{tenant_id}",
                        metadata={
                            **base_metadata,
                            **({"sections": sections} if index == 0 else {}),
                            "chunk_index": index,
                            "chunk_count": len(chunks),
                            "char_start": start,
                            "char_end": end,
                        },
                    )
                )
            )
        return IngestedDocument(
            document_id=document_id,
            chunk_ids=tuple(chunk_ids),
            chunk_count=len(chunk_ids),
        )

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
        search_k = max(top_k * 4, top_k)
        tenant_results = await self.store.search(
            query, namespace=f"tenant:{tenant_id}", top_k=search_k, min_score=0.05
        )
        public_results = await self.store.search(
            query, namespace="knowledge:public", top_k=search_k, min_score=0.05
        )
        results = sorted(
            [
                result
                for result in [*tenant_results, *public_results]
                if result.document.metadata.get("knowledge_status", "active") == "active"
            ],
            key=lambda result: _hybrid_score(query, result),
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
        return [KnowledgeChunk(content=result.document.content, source_id=str(result.document.metadata.get("source_id", result.document.id)), source_type=str(result.document.metadata.get("source_type", "unknown")), citation=str(result.document.metadata.get("citation", "")), metadata={**result.document.metadata, "score": _hybrid_score(query, result)}) for result in results]

    async def grounded_context(self, *, tenant_id: str, query: str, top_k: int = 5) -> dict[str, Any]:
        chunks = await self.retrieve(tenant_id=tenant_id, query=query, top_k=top_k)
        return {"context": "\n\n".join(chunk.content for chunk in chunks), "citations": [chunk.citation for chunk in chunks], "sources": [chunk.source_id for chunk in chunks]}


def _hybrid_score(query: str, result: VectorSearchResult) -> float:
    """Blend semantic similarity with bounded lexical overlap."""
    query_terms = set(re.findall(r"[\wÀ-ÿ]{3,}", query.casefold()))
    content_terms = set(re.findall(r"[\wÀ-ÿ]{3,}", result.document.content.casefold()))
    lexical = len(query_terms & content_terms) / max(1, len(query_terms))
    return min(1.0, max(0.0, 0.75 * result.score + 0.25 * lexical))
