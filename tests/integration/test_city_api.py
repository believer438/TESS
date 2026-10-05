from fastapi.testclient import TestClient


def test_city_api_exposes_goma_knowledge_with_provenance(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    snapshot = client.get("/api/v1/city/snapshot", headers=auth_headers)
    assert snapshot.status_code == 200
    assert snapshot.json()["city"] == "Goma"
    if client.app.state.platform.db_available:
        assert snapshot.json()["knowledge_mode"] == "SUPABASE_GEO"
        assert snapshot.json()["source_policy"] == "supabase_geo_only"
    else:
        assert snapshot.json()["knowledge_mode"] == "PHASE0_SEED"

    resolved = client.get(
        "/api/v1/city/resolve",
        headers=auth_headers,
        params={"name": "Grand marché"},
    )
    if client.app.state.platform.db_available:
        assert resolved.status_code == 404
    else:
        assert resolved.status_code == 200
        body = resolved.json()
        assert body["node_id"] == "biz_market_001"
        assert body["sources"]
        assert body["confidence"] >= 0.0
