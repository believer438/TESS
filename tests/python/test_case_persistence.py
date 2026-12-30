"""Regression checks for durable case lifecycle queries."""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.exc import IntegrityError

from core.cases.persistence import PostgresCaseStore
from core.cases.service import CaseRecord, CaseService, CaseStatus


class _Result:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def scalar_one_or_none(self) -> dict[str, Any]:
        return self._payload


class _Session:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.params: dict[str, Any] | None = None
        self.query: str | None = None

    async def __aenter__(self) -> "_Session":
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    async def execute(self, _query: Any, params: dict[str, Any]) -> _Result:
        self.params = params
        self.query = str(_query)
        return _Result(self.payload)


class _Database:
    def __init__(self, session: _Session) -> None:
        self._session = session

    def session(self) -> _Session:
        return self._session


@pytest.mark.asyncio
async def test_postgres_pending_query_restores_reopened_case() -> None:
    now = datetime.now(UTC)
    case = CaseRecord(
        case_id="case_reopened",
        user_id="user_1",
        session_id="session_1",
        status=CaseStatus.REOPENED,
        created_at=now,
        updated_at=now,
    )
    session = _Session(case.model_dump(mode="json"))
    store = PostgresCaseStore(_Database(session))  # type: ignore[arg-type]

    restored = await store.get_pending("user_1", "session_1")

    assert restored is not None
    assert restored.case_id == case.case_id
    assert restored.status is CaseStatus.REOPENED
    assert session.params is not None
    assert session.params["reopened"] == CaseStatus.REOPENED.value


@pytest.mark.asyncio
async def test_postgres_confirmation_consumption_is_conditional_and_single_use() -> None:
    session = _Session("case_1")
    store = PostgresCaseStore(_Database(session))  # type: ignore[arg-type]

    consumed = await store.consume_pending_action(
        case_id="case_1",
        user_id="user_1",
        session_id="session_1",
        operation_hash="c" * 64,
    )

    assert consumed is True
    assert session.params == {
        "case_id": "case_1",
        "user_id": "user_1",
        "session_id": "session_1",
        "operation_hash": "c" * 64,
        "consumed_at": session.params["consumed_at"],
    }
    assert session.query is not None
    assert "status = 'AWAITING_CONFIRMATION'" in session.query
    assert "operation_hash}' = :operation_hash" in session.query
    assert "consumed_at}' IS NULL" in session.query
    assert "CAST(payload #>> '{collected,pending_action,expires_at}' AS timestamptz)" in session.query


@pytest.mark.asyncio
async def test_postgres_case_store_returns_winning_case_after_dedupe_race() -> None:
    now = datetime.now(UTC)
    winning_case = CaseRecord(
        case_id="case_winner",
        user_id="user_1",
        session_id="session_1",
        dedupe_key="task:case.create",
        status=CaseStatus.NEEDS_INFORMATION,
        created_at=now,
        updated_at=now,
    )

    class _CollisionSession(_Session):
        async def execute(self, query: Any, params: dict[str, Any]) -> _Result:
            if "INSERT INTO core.case_records" in str(query):
                original = SimpleNamespace(
                    constraint_name="case_records_dedupe_unique_idx"
                )
                raise IntegrityError(str(query), params, original)
            self.params = params
            return _Result(winning_case.model_dump(mode="json"))

    session = _CollisionSession(winning_case.model_dump(mode="json"))
    store = PostgresCaseStore(_Database(session))  # type: ignore[arg-type]
    incoming_case = CaseRecord(
        case_id="case_loser",
        user_id="user_1",
        session_id="session_1",
        dedupe_key="task:case.create",
        status=CaseStatus.NEEDS_INFORMATION,
        created_at=now,
        updated_at=now,
    )

    persisted = await store.save(incoming_case)

    assert persisted.case_id == winning_case.case_id
    assert session.params == {
        "user_id": "user_1",
        "dedupe_key": "task:case.create",
        "status_0": "ASSIGNED",
        "status_1": "AWAITING_CONFIRMATION",
        "status_2": "DRAFT",
        "status_3": "ESCALATED",
        "status_4": "FAILED",
        "status_5": "NEEDS_INFORMATION",
        "status_6": "REOPENED",
        "status_7": "RUNNING",
        "status_8": "UNAVAILABLE",
    }


@pytest.mark.asyncio
async def test_case_service_returns_persisted_record_from_dedupe_race(tmp_path) -> None:
    now = datetime.now(UTC)
    winning_case = CaseRecord(
        case_id="case_winner",
        user_id="user_1",
        session_id="session_1",
        dedupe_key="task:case.create",
        status=CaseStatus.NEEDS_INFORMATION,
        created_at=now,
        updated_at=now,
    )

    class _Store:
        async def save(self, _case: CaseRecord) -> CaseRecord:
            return winning_case

    service = CaseService(path=tmp_path / "cases.json", store=_Store())
    incoming_case = CaseRecord(
        case_id="case_loser",
        user_id="user_1",
        session_id="session_1",
        dedupe_key="task:case.create",
        status=CaseStatus.NEEDS_INFORMATION,
        created_at=now,
        updated_at=now,
    )

    persisted = await service.upsert(incoming_case)

    assert persisted.case_id == winning_case.case_id
