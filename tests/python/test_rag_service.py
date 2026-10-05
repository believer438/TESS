import pytest

from core.knowledge.rag import RAGService
from core.memory.vector_store import VectorDocument, VectorSearchResult


class FakeVectorStore:
    def __init__(self) -> None:
        self.namespace = None
        self.namespaces = []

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


@pytest.mark.asyncio
async def test_rag_retrieval_is_tenant_scoped_and_preserves_provenance():
    store = FakeVectorStore()
    service = RAGService(store=store)

    chunks = await service.retrieve(tenant_id="user-1", query="service", top_k=3)

    assert store.namespaces == ["tenant:user-1", "knowledge:public"]
    assert chunks[0].source_id == "source-1"
    assert chunks[0].source_type == "human_review"
    assert chunks[0].citation == "registre interne"
