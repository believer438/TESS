"""Catalogue et lecture ciblée des extraits documentaires."""

import pytest

from core.intelligence.internal_requests import compact_internal_resolution, resolve_internal_requests
from core.intelligence.providers.heuristic import HeuristicEmbeddingProvider
from core.knowledge.rag import RAGService
from core.memory.persistent import SQLiteVectorStore
from core.memory.vector_store import InMemoryVectorStore
from core.knowledge.rag import document_sections


@pytest.mark.asyncio
@pytest.mark.parametrize("backend", ["memory", "sqlite"])
async def test_document_catalog_then_excerpt(tmp_path, backend):
    if backend == "memory":
        store = InMemoryVectorStore()
        store._embedder = HeuristicEmbeddingProvider(32)
    else:
        store = SQLiteVectorStore(tmp_path / "documents.sqlite3", dimension=32)
    rag = RAGService(store=store)
    await rag.ingest_document(tenant_id="u", document_id="book", content="Chapitre un. " * 15,
                              source_type="book", citation="Livre", metadata={"title": "Guide"},
                              max_chars=64, overlap_chars=8)
    catalog = await resolve_internal_requests(
        knowledge_request={"catalog": True},
        retrieve_documents=lambda *, request: rag.document_view(tenant_id="u", request=request),
    )
    view = compact_internal_resolution(catalog)["requests"]["documents"]
    assert view["catalog"][0]["document_id"] == "book"
    assert view["catalog"][0]["title"] == "Guide"
    assert "content" not in str(view)
    excerpt = await rag.document_view(tenant_id="u", request={"document_id": "book", "chunk_index": 1})
    assert excerpt["excerpt"]["metadata"]["chunk_index"] == 1
    assert len(excerpt["excerpt"]["content"]) <= 64
    if backend == "sqlite":
        store.close()


@pytest.mark.asyncio
async def test_catalog_pagination_and_invalid_requests():
    store = InMemoryVectorStore()
    store._embedder = HeuristicEmbeddingProvider(32)
    rag = RAGService(store=store)
    for i in range(11):
        await rag.ingest_document(tenant_id="u", document_id=f"doc{i:02}", content="Texte",
                                  source_type="guide", citation="Guide")
    page = await rag.document_view(tenant_id="u", request={"catalog": True})
    assert len(page["catalog"]) == 10 and page["next_offset"] == 10
    last = await rag.document_view(tenant_id="u", request={"catalog": True, "offset": 10})
    assert len(last["catalog"]) == 1 and last["next_offset"] is None
    assert (await rag.document_view(tenant_id="u", request={"document_id": "doc00", "chunk_index": True}))["status"] == "needs_scope"
    assert (await rag.document_view(tenant_id="u", request={"catalog": True, "offset": -1}))["status"] == "needs_scope"


def test_markdown_section_index_maps_headings_to_small_chunks():
    text = "# Chapitre un\n" + "Texte utile. " * 8 + "\n## Suite\n" + "Détail. " * 8
    from core.knowledge.rag import chunk_document_text
    chunks = chunk_document_text(text, max_chars=64, overlap_chars=8)
    sections = document_sections(text, chunks)
    assert sections[0]["title"] == "Chapitre un"
    assert sections[0]["chunk_index"] == 0
    assert sections[1]["title"] == "Suite"
    assert sections[1]["chunk_index"] > 0
