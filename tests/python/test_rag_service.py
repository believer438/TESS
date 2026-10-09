import pytest

from core.knowledge.rag import RAGService, extract_document_text
from core.memory.vector_store import VectorDocument, VectorSearchResult


class FakeVectorStore:
    def __init__(self) -> None:
        self.namespace = None
        self.namespaces = []
        self.documents = []

    async def search(self, query, *, top_k=5, namespace=None, min_score=0.0):
        self.namespace = namespace
        self.namespaces.append(namespace)
        return [
            VectorSearchResult(
                document=VectorDocument(
                    id="knowledge:1",
                    namespace=namespace or "",
                    content="Réponse vérifiée",
                    metadata={
                        "source_id": "source-1",
                        "source_type": "human_review",
                        "citation": "registre interne",
                    },
                ),
                score=0.91,
                distance=0.09,
            )
        ][:top_k]

    async def upsert(self, document):
        self.documents.append(document)
        return document.id


@pytest.mark.asyncio
async def test_rag_retrieval_is_tenant_scoped_and_preserves_provenance():
    store = FakeVectorStore()
    service = RAGService(store=store)

    chunks = await service.retrieve(tenant_id="user-1", query="service", top_k=3)

    assert store.namespaces == ["tenant:user-1", "knowledge:public"]
    assert chunks[0].source_id == "source-1"
    assert chunks[0].source_type == "human_review"
    assert chunks[0].citation == "registre interne"


@pytest.mark.asyncio
async def test_document_ingestion_chunks_text_and_preserves_lineage() -> None:
    store = FakeVectorStore()
    service = RAGService(store=store)

    result = await service.ingest_document(
        tenant_id="user-1",
        document_id="policy-1",
        content="Première phrase de la politique. Deuxième phrase avec une règle importante. "
        "Troisième phrase de référence.",
        source_type="policy",
        citation="policy-1#page-1",
        metadata={"knowledge_version": 3, "verification_status": "verified"},
        max_chars=64,
        overlap_chars=8,
    )

    assert result.document_id == "policy-1"
    assert result.chunk_count >= 2
    assert result.chunk_ids[0] == "document:policy-1:chunk:0"
    assert store.documents[0].metadata["source_id"] == "policy-1"
    assert store.documents[0].metadata["knowledge_status"] == "active"


def test_document_extraction_handles_html_and_json_without_executing_content() -> None:
    html = extract_document_text(
        "<h1>Procédure</h1><script>alert('ignore')</script><p>Étape sûre.</p>",
        media_type="text/html",
    )
    assert "Procédure" in html.text
    assert "alert" not in html.text
    assert html.extraction_method == "html_text"

    structured = extract_document_text(
        '{"instruction": "ne pas exécuter", "version": 2}',
        media_type="application/json",
    )
    assert "ne pas exécuter" in structured.text
    assert structured.extraction_method == "json_text"
