from datetime import datetime, timezone

import pytest

from core.cases import CaseRecord, CaseService, CaseStatus
from core.api.services.orchestrator import OrchestratorService
from core.events.bus import AsyncEventBus, EventType


async def test_case_service_persists_pending_case_and_enforces_owner(tmp_path):
    path = tmp_path / "cases.json"
    service = CaseService(path=path)
    case = await service.create_or_update(
        user_id="user-1",
        session_id="session-1",
        values={
            "type": "incident",
            "domain": "security",
            "status": CaseStatus.NEEDS_INFORMATION,
            "next_question": "Où cela se passe-t-il ?",
            "draft_text": "Je veux signaler quelque chose",
        },
        event={"type": "CREATED"},
    )

    restored = CaseService(path=path)
    pending = await restored.get_pending("user-1", "session-1")
    assert pending is not None
    assert pending.case_id == case.case_id
    assert pending.status == CaseStatus.NEEDS_INFORMATION
    assert await restored.get_pending("other-user", "session-1") is None


async def test_case_lifecycle_emits_minimal_user_scoped_events(tmp_path):
    bus = AsyncEventBus()
    observed = []
    bus.subscribe("*", observed.append)
    service = CaseService(path=tmp_path / "cases.json", event_bus=bus)

    case = await service.create_or_update(
        user_id="user-1",
        session_id="session-1",
        values={
            "description": "Détail privé qui ne doit pas entrer dans le flux SSE",
            "status": CaseStatus.NEEDS_INFORMATION,
        },
        event={"type": "INTAKE_CREATED", "request_id": "req-case-1"},
    )
    updated = await service.assign(
        case_id=case.case_id,
        user_id="user-1",
        assignee="operator-1",
        idempotency_key="assign-case-1",
    )

    assert updated is not None
    assert [item.event_type for item in observed] == [
        str(EventType.CASE_CREATED),
        str(EventType.CASE_STATUS_CHANGED),
    ]
    created = observed[0]
    assert created.correlation_id == "req-case-1"
    assert created.payload == {
        "user_id": "user-1",
        "session_id": "session-1",
        "case_id": case.case_id,
        "status": "NEEDS_INFORMATION",
        "previous_status": None,
        "case_event_type": "INTAKE_CREATED",
    }
    assert "description" not in created.payload


async def test_case_service_persists_exact_pending_action_binding(tmp_path):
    path = tmp_path / "cases.json"
    service = CaseService(path=path)
    binding = {
        "user_id": "user-1",
        "session_id": "session-1",
        "agent_id": "call-agent",
        "tool_id": "make_call",
        "operation_hash": "a" * 64,
        "issued_at": "2026-12-21T12:00:00+00:00",
        "expires_at": "2026-12-21T12:10:00+00:00",
    }
    case = await service.create_or_update(
        user_id="user-1",
        session_id="session-1",
        values={
            "status": CaseStatus.AWAITING_CONFIRMATION,
            "collected": {"pending_action": binding},
        },
        event={"type": "AWAITING_CONFIRMATION", "operation_hash": binding["operation_hash"]},
    )

    restored = await CaseService(path=path).get_pending("user-1", "session-1")
    assert restored is not None
    assert restored.case_id == case.case_id
    assert restored.collected["pending_action"] == binding
    assert await CaseService(path=path).get_pending("user-1", "other-session") is None


async def test_case_service_consumes_confirmation_binding_once(tmp_path):
    service = CaseService(path=tmp_path / "cases.json")
    binding = {
        "user_id": "user-1",
        "session_id": "session-1",
        "agent_id": "call-agent",
        "tool_id": "make_call",
        "operation_hash": "b" * 64,
        "issued_at": "2026-12-21T12:00:00+00:00",
        "expires_at": "2099-12-21T12:10:00+00:00",
    }
    case = await service.create_or_update(
        user_id="user-1",
        session_id="session-1",
        values={
            "status": CaseStatus.AWAITING_CONFIRMATION,
            "collected": {"pending_action": binding},
        },
    )
    args = {
        "case_id": case.case_id,
        "user_id": "user-1",
        "session_id": "session-1",
        "operation_hash": binding["operation_hash"],
    }

    assert await service.consume_pending_action(**args) is True
    assert await service.consume_pending_action(**args) is False


async def test_case_status_transition_is_recorded(tmp_path):
    service = CaseService(path=tmp_path / "cases.json")
    case = await service.create_or_update(
        user_id="user-1",
        session_id="session-1",
        values={"status": CaseStatus.AWAITING_CONFIRMATION},
        event={"type": "AWAITING_CONFIRMATION"},
    )
    updated = await service.create_or_update(
        user_id="user-1",
        session_id="session-1",
        values={"status": CaseStatus.FAILED},
        existing=case,
        event={"type": "FAILED", "error": "provider unavailable"},
    )
    assert updated.status == CaseStatus.FAILED


async def test_case_lifecycle_is_persistent_and_idempotent(tmp_path):
    service = CaseService(path=tmp_path / "cases.json")
    case = await service.create_or_update(
        user_id="user-1",
        session_id="session-1",
        values={"status": CaseStatus.NEEDS_INFORMATION, "priority": "P1"},
    )

    assigned = await service.assign(
        case_id=case.case_id, user_id="user-1", assignee="operator-1",
        service="city-response", idempotency_key="assign-1",
    )
    assert assigned is not None
    assert assigned.status == CaseStatus.ASSIGNED
    escalated = await service.escalate(
        case_id=case.case_id, user_id="user-1", reason="aucun accusé reçu",
        idempotency_key="escalate-1",
    )
    assert escalated is not None
    assert escalated.status == CaseStatus.ESCALATED
    repeated = await service.escalate(
        case_id=case.case_id, user_id="user-1", reason="réessai réseau",
        idempotency_key="escalate-1",
    )
    assert repeated is not None
    assert repeated.escalations[-1]["reason"] == "aucun accusé reçu"
    assert len([event for event in repeated.events if event.get("idempotency_key") == "escalate-1"]) == 1
    resolved = await service.resolve(
        case_id=case.case_id, user_id="user-1", summary="traitement documenté",
    )
    assert resolved is not None
    assert resolved.status == CaseStatus.RESOLVED
    reopened = await service.reopen(
        case_id=case.case_id, user_id="user-1", reason="nouvel élément",
    )
    assert reopened is not None
    assert reopened.status == CaseStatus.REOPENED
    assert (await CaseService(path=tmp_path / "cases.json").get(case.case_id, "user-1")).status == CaseStatus.REOPENED


async def test_replayed_assignment_does_not_change_assignee_or_audit_actor(tmp_path):
    service = CaseService(path=tmp_path / "cases.json")
    case = await service.create_or_update(
        user_id="citizen-1", session_id="session-1", values={"status": CaseStatus.NEEDS_INFORMATION}
    )
    assigned = await service.assign(
        case_id=case.case_id,
        user_id=case.user_id,
        actor_id="operator-1",
        assignee="operator-1",
        idempotency_key="assign-once",
    )
    replay = await service.assign(
        case_id=case.case_id,
        user_id=case.user_id,
        actor_id="operator-2",
        assignee="operator-2",
        idempotency_key="assign-once",
    )

    assert assigned is not None and replay is not None
    assert replay.assigned_to == "operator-1"
    assignment_events = [event for event in replay.events if event.get("idempotency_key") == "assign-once"]
    assert len(assignment_events) == 1
    assert assignment_events[0]["actor_id"] == "operator-1"


async def test_case_dedupe_key_reuses_only_same_open_incident(tmp_path):
    service = CaseService(path=tmp_path / "cases.json")
    first = await service.create_or_update(
        user_id="user-1", session_id="session-1",
        values={"dedupe_key": "incident:fire:place-1", "status": CaseStatus.NEEDS_INFORMATION},
    )
    repeated = await service.create_or_update(
        user_id="user-1", session_id="session-2",
        values={"dedupe_key": "incident:fire:place-1", "description": "même feu"},
    )
    assert repeated.case_id == first.case_id
    other_user = await service.create_or_update(
        user_id="user-2", session_id="session-2",
        values={"dedupe_key": "incident:fire:place-1"},
    )
    assert other_user.case_id != first.case_id


async def test_case_resolution_requires_conditions_to_be_verified(tmp_path):
    service = CaseService(path=tmp_path / "cases.json")
    case = await service.create_or_update(
        user_id="user-1", session_id="session-1",
        values={"resolution_conditions": ["accuse reçu"]},
    )
    with pytest.raises(ValueError, match="conditions"):
        await service.resolve(case_id=case.case_id, user_id="user-1", summary="terminé")
    resolved = await service.resolve(
        case_id=case.case_id, user_id="user-1", summary="terminé", verified=True,
    )
    assert resolved is not None
    assert resolved.status == CaseStatus.RESOLVED
    assert resolved.resolution_verified is True


async def test_case_updates_keep_the_same_identity(tmp_path):
    service = CaseService(path=tmp_path / "cases.json")
    first = await service.create_or_update(
        user_id="user-1",
        session_id="session-1",
        values={"status": CaseStatus.NEEDS_INFORMATION, "draft_text": "problème école"},
        event={"type": "AWAITING_CONFIRMATION"},
    )
    updated = await service.create_or_update(
        user_id="user-1",
        session_id="session-1",
        values={"case_id": "wrong-new-id", "draft_text": "faits complémentaires"},
        existing=first,
        event={"type": "FAILED"},
    )
    assert updated.case_id == first.case_id
    assert len(await service.list_for_user("user-1")) == 1
    assert [event["type"] for event in updated.events] == [
        "AWAITING_CONFIRMATION",
        "FAILED",
    ]


async def test_follow_up_adds_facts_and_does_not_repeat_description_question(tmp_path):
    service = CaseService(path=tmp_path / "cases.json")
    case = await service.create_or_update(
        user_id="user-1",
        session_id="session-1",
        values={
            "status": CaseStatus.NEEDS_INFORMATION,
            "draft_text": "Je veux signaler quelque chose",
            "collected": {
                "missing_information": ["description", "location", "danger_immediate"]
            },
        },
    )

    updates = OrchestratorService._extract_case_updates(
        "Il y a un homme chez moi et un couteau, je suis sous le lit",
        pending_case=case,
        request_context={},
    )

    assert updates["description"].startswith("Il y a un homme")
    assert updates["collected"]["facts"]


async def test_follow_up_extracts_generic_address_people_and_immediate_danger(tmp_path):
    service = CaseService(path=tmp_path / "cases.json")
    case = await service.create_or_update(
        user_id="guest_session-user",
        session_id="session-1",
        values={
            "domain": "safety",
            "status": CaseStatus.NEEDS_INFORMATION,
            "requested_action": "collect_safety_report",
            "collected": {
                "missing_information": [
                    "location", "danger_immediate", "people_affected", "requested_action"
                ]
            },
        },
    )

    location = OrchestratorService._extract_case_updates(
        "Je suis dans le quartier Kasika avenue Kabega, ma fille est dans la chambre",
        pending_case=case,
        request_context={},
    )
    assert location["location"] == "Kasika avenue Kabega"
    assert "people_affected" in location["collected"]["known_fields"]

    immediate = OrchestratorService._extract_case_updates(
        "Le danger est immédiat oui, je veux seulement documenter les faits",
        pending_case=case,
        request_context={},
    )
    assert immediate["danger_immediate"] is True
    assert immediate["collected"]["requested_action"] == "document"

    affirmative = OrchestratorService._extract_case_updates(
        "Oui le danger est immédiat",
        pending_case=case,
        request_context={},
    )
    negative = OrchestratorService._extract_case_updates(
        "Non, le danger n'est pas immédiat",
        pending_case=case,
        request_context={},
    )
    assert affirmative["danger_immediate"] is True
    assert negative["danger_immediate"] is False


async def test_follow_up_keeps_progressive_location_phone_and_short_immediate(tmp_path):
    service = CaseService(path=tmp_path / "cases.json")
    case = await service.create_or_update(
        user_id="guest_session-user",
        session_id="session-1",
        values={
            "domain": "emergency",
            "status": CaseStatus.NEEDS_INFORMATION,
            "collected": {
                "missing_information": [
                    "city_or_location", "contact_phone", "danger_immediate"
                ]
            },
        },
    )

    neighbourhood = OrchestratorService._extract_case_updates(
        "le quartier Kasika", pending_case=case, request_context={}
    )
    assert neighbourhood["location"] == "Kasika"

    city_and_address = OrchestratorService._extract_case_updates(
        "la ville de Goma, l'adresse c'est Kasika avenue Kabega",
        pending_case=case,
        request_context={},
    )
    assert city_and_address["location"] == "Kasika avenue Kabega"
    assert city_and_address["collected"]["city"] == "Goma"

    phone = OrchestratorService._extract_case_updates(
        "0999371251", pending_case=case, request_context={}
    )
    assert phone["collected"]["contact_phone"] == "0999371251"

    immediate = OrchestratorService._extract_case_updates(
        "oui immédiat", pending_case=case, request_context={}
    )
    assert immediate["danger_immediate"] is True
    immediate_unaccented = OrchestratorService._extract_case_updates(
        "oui immediate", pending_case=case, request_context={}
    )
    assert immediate_unaccented["danger_immediate"] is True


async def test_guest_case_survives_restart_and_can_be_claimed(tmp_path):
    path = tmp_path / "cases.json"
    guest_service = CaseService(path=path)
    guest_case = await guest_service.create_or_update(
        user_id="guest_guest_session_1",
        session_id="guest_session_1",
        values={
            "domain": "safety",
            "status": CaseStatus.NEEDS_INFORMATION,
            "draft_text": "Je suis cachée et je demande de l'aide",
        },
        event={"type": "GUEST_NEEDS_INFORMATION"},
    )

    restored = CaseService(path=path)
    persisted = await restored.get_pending("guest_guest_session_1", "guest_session_1")
    assert persisted is not None
    assert persisted.case_id == guest_case.case_id

    claimed = await restored.create_or_update(
        user_id="user-1",
        session_id="guest_session_1",
        values=persisted.model_dump(mode="python"),
        existing=persisted,
        event={"type": "GUEST_CASE_CLAIMED"},
    )
    assert claimed.case_id == guest_case.case_id
    assert claimed.user_id == "user-1"
    assert await restored.get_pending("guest_guest_session_1", "guest_session_1") is None
    assert (await restored.get_pending("user-1", "guest_session_1")).case_id == guest_case.case_id


def test_explicit_danger_is_not_asked_again_as_a_question() -> None:
    updates = OrchestratorService._extract_case_updates(
        "Je suis en danger, on vient de me kidnapper et je suis enfermé",
        pending_case=None,
        request_context={},
    )
    assert updates["danger_immediate"] is True


def test_case_lookup_fallback_is_read_only_and_narrow() -> None:
    assert OrchestratorService._is_case_lookup_fallback("Ou est mon dossier ?")
    assert OrchestratorService._is_case_lookup_fallback("Donne-moi le code du signalement")
    assert not OrchestratorService._is_case_lookup_fallback("Je veux créer un dossier")


def test_follow_up_records_unknown_location_without_reasking_it() -> None:
    case = CaseRecord(
        case_id="case-unknown-location",
        user_id="guest-user",
        session_id="session-unknown-location",
        domain="safety",
        status=CaseStatus.NEEDS_INFORMATION,
        collected={"missing_information": ["location", "people_affected"]},
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    updates = OrchestratorService._extract_case_updates(
        "Je sais pas comment je peux le savoir",
        pending_case=case,
        request_context={},
    )
    assert updates["collected"]["unavailable_fields"] == ["location"]
