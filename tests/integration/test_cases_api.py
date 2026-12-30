"""Authorization and actor attribution for operator case actions."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient
import pytest

from core.api.dependencies import get_current_user
from core.api.schemas import UserContext
from core.cases import CaseService, CaseStatus


@pytest.mark.parametrize(
    ("action", "payload"),
    [
        ("assign", {"assignee": "operator-1"}),
        ("escalate", {"reason": "Aucun retour"}),
        ("acknowledge", {"details": {"channel": "in_app"}}),
        ("resolve", {"summary": "Traité", "verified": True}),
        ("reopen", {"reason": "Nouveau fait"}),
    ],
)
def test_case_operator_mutations_reject_regular_users(
    client: TestClient,
    auth_headers: dict[str, str],
    action: str,
    payload: dict,
) -> None:
    async def citizen_user() -> UserContext:
        return UserContext(user_id="citizen-2", session_id="session-citizen-2", roles=["user"])

    client.app.dependency_overrides[get_current_user] = citizen_user
    response = client.post(
        f"/api/v1/cases/case-not-visible/{action}",
        headers=auth_headers,
        json=payload,
    )
    client.app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 403


def test_coordination_dispatch_requires_dedicated_permission(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    async def citizen_user() -> UserContext:
        return UserContext(user_id="citizen-2", session_id="session-citizen-2", roles=["user"])

    client.app.dependency_overrides[get_current_user] = citizen_user
    response = client.post(
        "/api/v1/coordination/plans/coord-not-owned/dispatch",
        headers=auth_headers,
        json={"confirmed": True},
    )
    client.app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 403
    assert "coordination:dispatch" in response.json()["detail"]


def test_case_assignment_requires_operator_and_targets_citizen_case(
    client: TestClient,
    auth_headers: dict[str, str],
    tmp_path,
) -> None:
    case_service = CaseService(path=tmp_path / "cases.json")
    client.app.state.tess.orchestrator._case_service = case_service
    case = asyncio.run(
        case_service.create_or_update(
            user_id="citizen-owner",
            session_id="citizen-session",
            values={"status": CaseStatus.NEEDS_INFORMATION},
        )
    )

    async def citizen_user() -> UserContext:
        return UserContext(user_id="citizen-2", session_id="session-citizen-2", roles=["user"])

    client.app.dependency_overrides[get_current_user] = citizen_user
    forbidden = client.post(
        f"/api/v1/cases/{case.case_id}/assign",
        headers=auth_headers,
        json={"assignee": "operator-1"},
    )
    assert forbidden.status_code == 403

    async def operator_user() -> UserContext:
        return UserContext(
            user_id="operator-1",
            session_id="session-operator-1",
            roles=["emergency_operator"],
        )

    client.app.dependency_overrides[get_current_user] = operator_user
    assigned = client.post(
        f"/api/v1/cases/{case.case_id}/assign",
        headers=auth_headers,
        json={"assignee": "team-city", "service": "city-response", "idempotency_key": "assign-1"},
    )
    assert assigned.status_code == 200, assigned.text
    body = assigned.json()
    assert body["user_id"] == "citizen-owner"
    assert body["assigned_to"] == "team-city"
    event = next(item for item in body["events"] if item.get("idempotency_key") == "assign-1")
    assert event["actor_id"] == "operator-1"

    client.app.dependency_overrides.pop(get_current_user, None)
