"""Schéma audit.audit_logs — aligné AuditLogger / PostgresAuditBackend.

Consolide database/migrations/0002_audit_schema.sql dans Alembic.
Remplace la table ORM legacy (001) si présente.
"""

from __future__ import annotations

from alembic import op

revision = "002_audit_logs_schema"
down_revision = "001_initial_schemas"
branch_labels = None
depends_on = None

_AUDIT_DDL = """
CREATE TABLE IF NOT EXISTS audit.audit_logs (
  audit_id TEXT PRIMARY KEY,
  who TEXT NOT NULL,
  what TEXT NOT NULL,
  occurred_at TIMESTAMPTZ NOT NULL,
  where_location TEXT NOT NULL,
  why_reason TEXT NOT NULL,
  which_agent TEXT,
  which_tool TEXT,
  result_status TEXT NOT NULL CHECK (result_status IN (
    'success', 'denied', 'failed', 'pending', 'escalated'
  )),
  request_id TEXT NOT NULL DEFAULT '',
  correlation_id TEXT NOT NULL DEFAULT '',
  mission_id TEXT,
  policy_id TEXT,
  authorization_id TEXT,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

_INDEXES = (
    "CREATE INDEX IF NOT EXISTS audit_logs_who_time_idx "
    "ON audit.audit_logs (who, occurred_at DESC);",
    "CREATE INDEX IF NOT EXISTS audit_logs_agent_time_idx "
    "ON audit.audit_logs (which_agent, occurred_at DESC) "
    "WHERE which_agent IS NOT NULL;",
    "CREATE INDEX IF NOT EXISTS audit_logs_mission_time_idx "
    "ON audit.audit_logs (mission_id, occurred_at DESC) "
    "WHERE mission_id IS NOT NULL;",
    "CREATE INDEX IF NOT EXISTS audit_logs_correlation_idx "
    "ON audit.audit_logs (correlation_id, occurred_at DESC);",
    "CREATE INDEX IF NOT EXISTS audit_logs_result_time_idx "
    "ON audit.audit_logs (result_status, occurred_at DESC);",
)


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS audit;")
    op.execute(_AUDIT_DDL)
    for stmt in _INDEXES:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS audit.audit_logs_result_time_idx;")
    op.execute("DROP INDEX IF EXISTS audit.audit_logs_correlation_idx;")
    op.execute("DROP INDEX IF EXISTS audit.audit_logs_mission_time_idx;")
    op.execute("DROP INDEX IF EXISTS audit.audit_logs_agent_time_idx;")
    op.execute("DROP INDEX IF EXISTS audit.audit_logs_who_time_idx;")
    op.execute("DROP TABLE IF EXISTS audit.audit_logs;")
