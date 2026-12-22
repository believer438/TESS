from contextlib import asynccontextmanager

import pytest
from sqlalchemy.dialects import postgresql

from core.events.bus import create_event_envelope
from core.events.outbox import PostgresOutboxStore


class _Session:
    def __init__(self):
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)


class _Database:
    def __init__(self):
        self.session_instance = _Session()

    @asynccontextmanager
    async def session(self):
        yield self.session_instance


@pytest.mark.asyncio
async def test_postgres_outbox_append_ignores_duplicate_event_id():
    database = _Database()
    store = PostgresOutboxStore(database)
    event = create_event_envelope("TASK_CREATED", "test", "corr-1")

    await store.append(event)
    await store.append(event)

    assert len(database.session_instance.statements) == 2
    for statement in database.session_instance.statements:
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)
        assert "ON CONFLICT ON CONSTRAINT uq_core_outbox_event_id DO NOTHING" in sql
        assert event.event_id in compiled.params["aggregate_id"]
        assert compiled.params["payload"]["event_id"] == event.event_id
