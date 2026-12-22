from fastapi.testclient import TestClient


def test_autonomy_control_is_permissioned_and_fail_safe(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    forbidden = client.get("/api/v1/autonomy/status", headers=auth_headers)
    assert forbidden.status_code == 403

    client.app.state.settings.api_keys = [
        "operator=secret|autonomy:read,autonomy:control"
    ]
    headers = {"X-API-Key": "operator.secret"}
    status_response = client.get("/api/v1/autonomy/status", headers=headers)
    assert status_response.status_code == 200
    assert status_response.json()["state"] == "RUNNING"
    core = client.app.state.tess.orchestrator.core
    assert core.gatekeeper is client.app.state.tess.gatekeeper

    stopped = client.post(
        "/api/v1/autonomy/stop",
        headers=headers,
        json={"reason": "Maintenance opérateur"},
    )
    assert stopped.status_code == 200
    assert stopped.json()["state"] == "STOPPED"
    assert core.operator_stop_reason() == "Maintenance opérateur"

    resumed = client.post("/api/v1/autonomy/resume", headers=headers)
    assert resumed.status_code == 200
    assert resumed.json()["state"] == "RUNNING"
    assert core.operator_stop_reason() is None
