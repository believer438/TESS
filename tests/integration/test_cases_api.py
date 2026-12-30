"""Authorization and actor attribution for operator case actions."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient
import pytest

from core.api.dependencies import get_current_user
from core.api.schemas import UserContext
from core.cases import CaseService, CaseStatus
from core.coordination.service import CoordinationService
from core.ecosystem.service import ActorProfile, ActorStatus, ContactChannel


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
    challenge = client.post(
        "/api/v1/coordination/plans/coord-not-owned/confirmation",
        headers=auth_headers,
    )
    response = client.post(
        "/api/v1/coordination/plans/coord-not-owned/dispatch",
        headers=auth_headers,
        json={"confirmation_token": "x" * 40},
    )
    client.app.dependency_overrides.pop(get_current_user, None)

    assert challenge.status_code == 403
    assert response.status_code == 403
    assert "coordination:dispatch" in response.json()["detail"]


def test_coordination_confirmation_is_bound_and_redacts_internal_hashes(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    registry = client.app.state.tess.ecosystem
    asyncio.run(registry.register_actor(ActorProfile(
        actor_id="coord-actor",
        tenant_id="coord-user",
        display_name="Service vérifié",
        identity_status=ActorStatus.ACTIVE,
        capabilities=["inspect"],
        territories=["zone-a"],
        channels=[ContactChannel(channel="tess", address="verified-recipient", verified=True)],
    )))
    service = CoordinationService(registry)
    client.app.state.tess.coordination = service
    plan = asyncio.run(service.create_plan(
        user_id="coord-user",
        case_id="case-coord-confirm",
        capability="inspect",
        territory="zone-a",
        message="Vérifier la situation signalée.",
    ))

    async def dispatch_user() -> UserContext:
        return UserContext(
            user_id="coord-user",
            session_id="session-coord-user",
            permissions=["coordination:dispatch"],
        )

    client.app.dependency_overrides[get_current_user] = dispatch_user
    challenge = client.post(
        f"/api/v1/coordination/plans/{plan.request_id}/confirmation",
        headers=auth_headers,
    )
    assert challenge.status_code == 200, challenge.text
    assert challenge.headers["cache-control"] == "no-store"
    challenge_data = challenge.json()
    assert challenge_data["operation"]["participants"][0]["channel_addresses"] == {
        "tess": "verified-recipient",
    }
    token = challenge_data["confirmation_token"]

    wrong_confirmation = client.post(
        f"/api/v1/coordination/plans/{plan.request_id}/dispatch",
        headers=auth_headers,
        json={"confirmation_token": "z" * 40},
    )
    assert wrong_confirmation.status_code == 403

    dispatched = client.post(
        f"/api/v1/coordination/plans/{plan.request_id}/dispatch",
        headers=auth_headers,
        json={"confirmation_token": token},
    )
    assert dispatched.status_code == 200, dispatched.text
    response_data = dispatched.json()
    assert response_data["status"] == "UNAVAILABLE"
    assert "confirmation_token_hash" not in response_data
    assert "confirmation_action_hash" not in response_data

    stale_replay = client.post(
        f"/api/v1/coordination/plans/{plan.request_id}/dispatch",
        headers=auth_headers,
        json={"confirmation_token": token},
    )
    assert stale_replay.status_code == 403

    listed = client.get("/api/v1/coordination/plans", headers=auth_headers)
    assert listed.status_code == 200, listed.text
    assert "confirmation_token_hash" not in listed.json()[0]

    client.app.dependency_overrides.pop(get_current_user, None)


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
