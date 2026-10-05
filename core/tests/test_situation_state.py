"""Tests du contrat Situation State et de sa projection depuis un dossier."""

from datetime import UTC, datetime

import pytest

from core.cases.service import CaseRecord, CaseService, CaseStatus
from core.situations import SituationStateService


@pytest.mark.asyncio
async def test_case_projection_preserves_claims_and_unknowns(tmp_path) -> None:
    situations = SituationStateService(path=tmp_path / "situations.json")
    cases = CaseService(
        path=tmp_path / "cases.json",
        situation_service=situations,
    )
    now = datetime.now(UTC)
    case = CaseRecord(
        case_id="case_test",
        user_id="user_test",
        session_id="session_test",
        status=CaseStatus.NEEDS_INFORMATION,
        description="Personne inconnue derrière la maison",
        collected={
            "missing_information": ["location", "danger_immediate"],
            "facts": ["personne inconnue"],
        },
        created_at=now,
        updated_at=now,
    )

    await cases.upsert(case)
    state = await situations.get_for_case("case_test", "user_test")

    assert state is not None
    assert state.unknowns == ["location", "danger_immediate"]
    assert state.claims[0]["status"] == "CLAIMED"
    assert state.status == "WAITING_FOR_INFORMATION"
    assert await situations.get_for_case("case_test", "other_user") is None
    assert [item.case_id for item in await situations.list_for_user("user_test")] == ["case_test"]
    assert await situations.list_for_user("other_user") == []
