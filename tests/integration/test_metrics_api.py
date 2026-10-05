from fastapi.testclient import TestClient


def test_metrics_endpoint_exposes_runtime_aggregates(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.get("/api/v1/metrics", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert "agents_total" in body
    assert "alerts_total" in body
    assert "database_available" in body
    assert "service" in body


def test_metrics_endpoint_requires_monitoring_permission(
    client: TestClient, auth_headers: dict[str, str], monkeypatch
) -> None:
    monkeypatch.setenv("TESS_AUTH_DEV_BYPASS", "false")
    response = client.get("/api/v1/metrics", headers={"Authorization": "Bearer invalid"})
    assert response.status_code in {401, 403}
