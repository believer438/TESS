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


@pytest.mark.asyncio
async def test_model_can_select_only_the_requested_document_sections_and_excerpt():
    store = InMemoryVectorStore()
    store._embedder = HeuristicEmbeddingProvider(32)
    rag = RAGService(store=store)
    await rag.ingest_document(
        tenant_id="tenant-a",
        document_id="course-book",
        content=(
            "# Chapitre 1\n" + "Introduction sans rapport. " * 12
            + "\n# Chapitre 2\n" + "Détail précis sur les réseaux locaux. " * 14
            + "\n# Chapitre 3\n" + "Annexe distante. " * 12
        ),
        source_type="course",
        citation="Plan du cours",
        metadata={"title": "Architecture réseau"},
        max_chars=320,
        overlap_chars=16,
    )

    # Passage 1: le modèle demande le catalogue, qui ne contient aucun texte.
    catalog = await resolve_internal_requests(
        knowledge_request={"catalog": True},
        retrieve_documents=lambda *, request: rag.document_view(
            tenant_id="tenant-a", request=request
        ),
    )
    catalog_for_model = compact_internal_resolution(catalog)
    document = catalog_for_model["requests"]["documents"]["catalog"][0]
    assert document["document_id"] == "course-book"
    assert "content" not in str(catalog_for_model)

    # Passage 2: après lecture du sommaire, le modèle choisit un seul extrait.
    sections = await resolve_internal_requests(
        knowledge_request={"document_id": document["document_id"], "sections": True},
        retrieve_documents=lambda *, request: rag.document_view(
            tenant_id="tenant-a", request=request
        ),
    )
    sections_for_model = compact_internal_resolution(sections)
    section_list = sections_for_model["requests"]["documents"]["sections"]
    selected = next(section for section in section_list if section["title"] == "Chapitre 2")
    assert len(section_list) >= 3
    assert "réseaux locaux" not in str(sections_for_model)

    # Passage 3: un seul chunk lié au chapitre choisi est transmis.
    excerpt = await resolve_internal_requests(
        knowledge_request={
            "document_id": document["document_id"],
            "chunk_index": selected["chunk_index"],
        },
        retrieve_documents=lambda *, request: rag.document_view(
            tenant_id="tenant-a", request=request
        ),
    )
    excerpt_for_model = compact_internal_resolution(excerpt)
    excerpt_text = excerpt_for_model["requests"]["documents"]["excerpt"]["content"]
    assert "réseaux locaux" in excerpt_text
    assert "Annexe distante" not in excerpt_text

    # A document identifier selected from one tenant cannot read another one's data.
    denied = await rag.document_view(
        tenant_id="tenant-b",
        request={"document_id": "course-book", "chunk_index": selected["chunk_index"]},
    )
    assert denied["status"] == "unavailable"


def test_markdown_section_index_maps_headings_to_small_chunks():
    text = "# Chapitre un\n" + "Texte utile. " * 8 + "\n## Suite\n" + "Détail. " * 8
    from core.knowledge.rag import chunk_document_text
    chunks = chunk_document_text(text, max_chars=64, overlap_chars=8)
    sections = document_sections(text, chunks)
    assert sections[0]["title"] == "Chapitre un"
    assert sections[0]["chunk_index"] == 0
    assert sections[1]["title"] == "Suite"
    assert sections[1]["chunk_index"] > 0
