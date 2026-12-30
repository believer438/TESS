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
