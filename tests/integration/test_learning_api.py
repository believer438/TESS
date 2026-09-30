from fastapi.testclient import TestClient


def test_learning_feedback_is_submitted_but_review_is_protected(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    submitted = client.post(
        "/api/v1/learning/feedback",
        headers=auth_headers,
        json={
            "prompt": "Comment trouver le marché de Goma ?",
            "answer": "Réponse à corriger",
            "correction": "Utiliser une source locale vérifiée.",
            "rating": 2,
            "domain": "geo",
        },
    )
    assert submitted.status_code == 201, submitted.text
    feedback = submitted.json()
    assert feedback["status"] == "PENDING"

    listed = client.get("/api/v1/learning/feedback", headers=auth_headers)
    assert listed.status_code == 200
    assert any(item["feedback_id"] == feedback["feedback_id"] for item in listed.json())

    review = client.post(
        f"/api/v1/learning/feedback/{feedback['feedback_id']}/review",
        headers=auth_headers,
        json={"approve": True},
    )
    assert review.status_code == 403


def test_learning_knowledge_requires_explicit_scope(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = client.get("/api/v1/learning/knowledge", headers=auth_headers)
    assert response.status_code == 403
