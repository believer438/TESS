"""Persist a per-user idempotency key for follow-up creation."""

from alembic import op


revision = "021_followup_idempotency"
down_revision = "020_incident_operations_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE core.follow_ups "
        "ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(128)"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS follow_ups_user_idempotency_idx "
        "ON core.follow_ups(user_id, idempotency_key) "
        "WHERE idempotency_key IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS core.follow_ups_user_idempotency_idx")
    op.execute("ALTER TABLE core.follow_ups DROP COLUMN IF EXISTS idempotency_key")
