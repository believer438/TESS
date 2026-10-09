"""Indexes for the durable incident lifecycle and explicit deduplication."""

from alembic import op


revision = "020_incident_operations_indexes"
down_revision = "019_canonical_knowledge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS case_records_operations_queue_idx "
        "ON core.case_records(status, updated_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS case_records_dedupe_idx "
        "ON core.case_records(user_id, (payload ->> 'dedupe_key'), status) "
        "WHERE payload ->> 'dedupe_key' IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS core.case_records_dedupe_idx")
    op.execute("DROP INDEX IF EXISTS core.case_records_operations_queue_idx")
