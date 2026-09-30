from core.city.service import CityKnowledgeService


def test_goma_city_service_returns_provenance_and_confidence() -> None:
    service = CityKnowledgeService()
    results = service.search("grand marché")

    assert results
    market = results[0]
    assert market.name == "Marché central Goma"
    assert market.city == "Goma"
    assert market.sources
    assert market.freshness == "PHASE0_SEED"
    assert 0.0 <= market.confidence <= 1.0


def test_goma_alias_and_neighbors_are_resolved_through_facade() -> None:
    service = CityKnowledgeService()
    hospital = service.resolve("Hopital General")

    assert hospital is not None
    assert hospital.node_id == "inst_hop_gen"
    assert any(place.name == "Katindo" for place in service.neighbors(hospital.node_id))
