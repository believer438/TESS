"""Make persisted outbox appends idempotent by event identifier."""

from alembic import op

revision = "023_outbox_event_idempotency"
down_revision = "022_case_idempotency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Do not discard existing events during a migration. Operators must first
    # inspect and resolve any duplicates explicitly.
    op.execute(
        """DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM core.outbox_events
                GROUP BY aggregate_id
                HAVING COUNT(*) > 1
            ) THEN
                RAISE EXCEPTION
                    'Duplicate outbox aggregate_id values exist; resolve them before migration 023';
            END IF;
        END $$"""
    )
    op.execute(
        """ALTER TABLE core.outbox_events
        ADD CONSTRAINT uq_core_outbox_event_id UNIQUE (aggregate_id)"""
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE core.outbox_events "
        "DROP CONSTRAINT IF EXISTS uq_core_outbox_event_id"
    )
