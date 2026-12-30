from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import pytest

from core.coordination.persistence import PostgresCoordinationStore
from core.coordination.service import CoordinationRequest, CoordinationStatus


class _Result:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class _Session:
    def __init__(self, value):
        self.value = value
        self.statement = ""
        self.params = {}

    async def execute(self, statement, params):
        self.statement = str(statement)
        self.params = params
        return _Result(self.value)


class _Database:
    def __init__(self, session):
        self.test_session = session

    @asynccontextmanager
    async def session(self):
        yield self.test_session


class _SequenceSession:
    def __init__(self, values):
        self.values = list(values)
        self.statements = []

    async def execute(self, statement, params):
        self.statements.append((str(statement), params))
        return _Result(self.values.pop(0))


@pytest.mark.asyncio
async def test_postgres_dispatch_claim_is_a_conditional_atomic_update():
    db_session = _Session("coord-1")
    store = PostgresCoordinationStore(_Database(db_session))
    request = CoordinationRequest(
        request_id="coord-1",
        user_id="user-1",
        capability="inspect",
        message="Vérifier la zone.",
        status=CoordinationStatus.DISPATCHING,
        confirmation_token_hash="a" * 64,
        confirmation_action_hash="b" * 64,
        confirmation_expires_at=datetime.now(UTC) + timedelta(minutes=5),
        confirmation_consumed_at=datetime.now(UTC),
    )

    claimed = await store.claim_dispatch(request)

    assert claimed is True
    assert "UPDATE core.coordination_requests" in db_session.statement
    assert "status IN ('WAITING_CONFIRMATION', 'UNAVAILABLE')" in db_session.statement
    assert "confirmation_consumed_at' IS NULL" in db_session.statement
    assert "confirmation_token_hash" in db_session.statement
    assert db_session.params["status"] == "DISPATCHING"
    assert '"status": "DISPATCHING"' in db_session.params["payload"]


@pytest.mark.asyncio
async def test_postgres_dispatch_claim_reports_a_previous_claim():
    store = PostgresCoordinationStore(_Database(_Session(None)))
    request = CoordinationRequest(
        request_id="coord-1",
        user_id="user-1",
        capability="inspect",
        message="Vérifier la zone.",
        status=CoordinationStatus.DISPATCHING,
        confirmation_token_hash="a" * 64,
        confirmation_action_hash="b" * 64,
        confirmation_expires_at=datetime.now(UTC) + timedelta(minutes=5),
        confirmation_consumed_at=datetime.now(UTC),
    )

    assert await store.claim_dispatch(request) is False


@pytest.mark.asyncio
async def test_postgres_case_need_plan_insert_does_not_overwrite_existing_state():
    existing = CoordinationRequest(
        request_id="coord-deterministic",
        user_id="user-1",
        case_id="case-1",
        capability="inspect",
        territory="zone-a",
        message="Earlier message",
        status=CoordinationStatus.WAITING_CONFIRMATION,
    )
    db_session = _SequenceSession([None, existing.model_dump(mode="json")])
    store = PostgresCoordinationStore(_Database(db_session))
    candidate = CoordinationRequest(
        request_id="coord-deterministic",
        user_id="user-1",
        case_id="case-1",
        capability="inspect",
        territory="zone-a",
        message="Retry message",
    )

    result = await store.create_if_absent(candidate)

    assert "ON CONFLICT (request_id) DO NOTHING" in db_session.statements[0][0]
    assert result.status == CoordinationStatus.WAITING_CONFIRMATION
    assert result.message == "Earlier message"
