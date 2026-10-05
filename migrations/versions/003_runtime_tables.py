"""Tables additives pour mémoire, idempotence de tâches et provenance RAG."""
from alembic import op

revision = "003_runtime_tables"
down_revision = "002_audit_logs_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Complete the ORM tables created by revision 001.

    Revision 001 calls ``Base.metadata.create_all``.  Therefore a plain
    ``CREATE TABLE IF NOT EXISTS`` here does not add columns when the ORM
    already created the table.  Keep this migration additive so a fresh
    database and an existing installation follow the same contract.
    """
    op.execute("CREATE SCHEMA IF NOT EXISTS core")
    # ``memory_records`` already exists from the ORM model in 001.  These
    # fields are the durable RAG contract and are added without destroying
    # data from an older deployment.
    op.execute("ALTER TABLE core.memory_records ADD COLUMN IF NOT EXISTS namespace VARCHAR(255) NOT NULL DEFAULT 'default'")
    op.execute("ALTER TABLE core.memory_records ADD COLUMN IF NOT EXISTS source_id VARCHAR(255)")
    op.execute("ALTER TABLE core.memory_records ADD COLUMN IF NOT EXISTS source_type VARCHAR(64)")
    op.execute("ALTER TABLE core.memory_records ADD COLUMN IF NOT EXISTS citation TEXT")
    op.execute("ALTER TABLE core.memory_records ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'::jsonb")
    op.execute("CREATE INDEX IF NOT EXISTS memory_records_tenant_namespace_idx ON core.memory_records (tenant_id, namespace)")
    # Same compatibility rule for task_runs.  The ORM table has the core
    # fields already; these ALTERs cover databases created from an older
    # migration set without replacing task history.
    op.execute("ALTER TABLE core.task_runs ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(255) NOT NULL DEFAULT 'legacy'")
    op.execute("ALTER TABLE core.task_runs ADD COLUMN IF NOT EXISTS task_type VARCHAR(128) NOT NULL DEFAULT 'legacy'")
    op.execute("ALTER TABLE core.task_runs ADD COLUMN IF NOT EXISTS status VARCHAR(32) NOT NULL DEFAULT 'PENDING'")
    op.execute("ALTER TABLE core.task_runs ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE core.task_runs ADD COLUMN IF NOT EXISTS result JSONB")
    op.execute("ALTER TABLE core.task_runs ADD COLUMN IF NOT EXISTS error TEXT")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS task_runs_tenant_idempotency_idx ON core.task_runs (tenant_id, idempotency_key)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.task_runs")
    op.execute("DROP TABLE IF EXISTS core.memory_records")
