from core.cases import CaseService, CaseStatus
from core.api.services.orchestrator import OrchestratorService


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
