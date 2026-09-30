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

    stopped = client.post(
        "/api/v1/autonomy/stop",
        headers=headers,
        json={"reason": "Maintenance opérateur"},
    )
    assert stopped.status_code == 200
    assert stopped.json()["state"] == "STOPPED"

    resumed = client.post("/api/v1/autonomy/resume", headers=headers)
    assert resumed.status_code == 200
    assert resumed.json()["state"] == "RUNNING"
