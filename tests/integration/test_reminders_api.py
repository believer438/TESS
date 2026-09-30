from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient


def test_reminder_api_creates_and_lists_only_authenticated_user(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.post(
        "/api/v1/reminders",
        headers=auth_headers,
        json={
            "message": "Réunion de quartier",
            "due_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            "channel": "in_app",
        },
    )
    assert response.status_code == 201, response.text
    reminder = response.json()
    assert reminder["status"] == "PENDING"
    assert reminder["channel"] == "in_app"

    listed = client.get("/api/v1/reminders", headers=auth_headers)
    assert listed.status_code == 200, listed.text
    assert any(item["reminder_id"] == reminder["reminder_id"] for item in listed.json())

    completed = client.post(
        f"/api/v1/reminders/{reminder['reminder_id']}/complete",
        headers=auth_headers,
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "COMPLETED"


def test_reminder_api_rejects_naive_date(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.post(
        "/api/v1/reminders",
        headers=auth_headers,
        json={"message": "x", "due_at": "2030-01-01T10:00:00"},
    )
    assert response.status_code == 422
