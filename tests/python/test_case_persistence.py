"""Regression checks for durable case lifecycle queries."""

from datetime import UTC, datetime
from typing import Any

import pytest

from core.cases.persistence import PostgresCaseStore
from core.cases.service import CaseRecord, CaseStatus


class _Result:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def scalar_one_or_none(self) -> dict[str, Any]:
        return self._payload


class _Session:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.params: dict[str, Any] | None = None

    async def __aenter__(self) -> "_Session":
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    async def execute(self, _query: Any, params: dict[str, Any]) -> _Result:
        self.params = params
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
