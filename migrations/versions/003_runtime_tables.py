"""Tables additives pour mémoire, idempotence de tâches et provenance RAG."""
from alembic import op

revision = "003_runtime_tables"
down_revision = "002_audit_logs_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS core")
    op.execute("""CREATE TABLE IF NOT EXISTS core.memory_records (
        id UUID PRIMARY KEY,
        tenant_id UUID NOT NULL,
        namespace VARCHAR(255) NOT NULL,
        source_id VARCHAR(255), source_type VARCHAR(64), citation TEXT,
        content TEXT NOT NULL, embedding JSONB,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        deleted_at TIMESTAMPTZ
    )""")
    op.execute("CREATE INDEX IF NOT EXISTS memory_records_tenant_namespace_idx ON core.memory_records (tenant_id, namespace)")
    op.execute("""CREATE TABLE IF NOT EXISTS core.task_runs (
        id UUID PRIMARY KEY, tenant_id UUID NOT NULL,
        idempotency_key VARCHAR(255) NOT NULL, task_type VARCHAR(128) NOT NULL,
        status VARCHAR(32) NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        result JSONB, error TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (tenant_id, idempotency_key)
    )""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.task_runs")
    op.execute("DROP TABLE IF EXISTS core.memory_records")
