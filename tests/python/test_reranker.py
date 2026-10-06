import pytest

from core.intelligence.providers.heuristic import HeuristicReranker
from core.intelligence.types import RerankCandidate


@pytest.mark.asyncio
async def test_heuristic_reranker_prioritizes_query_terms_and_bounds_results() -> None:
    result = await HeuristicReranker().rerank(
        "solde bancaire",
        [
            RerankCandidate(candidate_id="irrelevant", content="Météo de Goma", score=0.9),
            RerankCandidate(candidate_id="relevant", content="Votre solde bancaire actuel", score=0.4),
        ],
        top_k=1,
    )
    assert [item.candidate_id for item in result] == ["relevant"]
    assert result[0].score > 0.0
