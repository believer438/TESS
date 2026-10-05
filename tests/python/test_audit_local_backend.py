import json

import pytest

from core.audit.backends import LocalJsonAuditBackend
from core.audit.models import AuditLogEntry


@pytest.mark.asyncio
async def test_local_audit_backend_persists_redacted_entry(tmp_path) -> None:
    path = tmp_path / "audit.jsonl"
    backend = LocalJsonAuditBackend(path)
    entry = AuditLogEntry.create(
        who="usr_1",
        what="invoke_tool",
        where="core",
        why="read-only lookup",
        metadata={"safe": "ok", "token": "[REDACTED]"},
    )

    await backend.write(entry)

    rows = path.read_text(encoding="utf-8").splitlines()
    assert len(rows) == 1
    record = json.loads(rows[0])
    assert record["audit_id"] == entry.audit_id
    assert record["when"].endswith("+00:00")
    assert record["metadata"]["token"] == "[REDACTED]"


@pytest.mark.asyncio
async def test_local_audit_backend_appends_across_instances(tmp_path) -> None:
    path = tmp_path / "audit.jsonl"
    first = LocalJsonAuditBackend(path)
    second = LocalJsonAuditBackend(path)

    await first.write(AuditLogEntry.create(who="u1", what="one", where="core", why="test"))
    await second.write(AuditLogEntry.create(who="u2", what="two", where="core", why="test"))

    assert len(path.read_text(encoding="utf-8").splitlines()) == 2
