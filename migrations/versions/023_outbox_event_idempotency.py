"""Make persisted outbox appends idempotent by event identifier."""

from alembic import op

revision = "023_outbox_event_idempotency"
down_revision = "022_case_idempotency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The canonical ORM metadata may already have created this constraint in
    # revision 001. Keep the migration safe both for fresh and older databases.
    op.execute(
        """DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM pg_constraint
                WHERE conrelid = 'core.outbox_events'::regclass
                  AND conname = 'uq_core_outbox_event_id'
            ) THEN
                IF EXISTS (
                    SELECT 1 FROM core.outbox_events
                    GROUP BY aggregate_id
                    HAVING COUNT(*) > 1
                ) THEN
                    RAISE EXCEPTION
                        'Duplicate outbox aggregate_id values exist; resolve them before migration 023';
                END IF;

                ALTER TABLE core.outbox_events
                ADD CONSTRAINT uq_core_outbox_event_id UNIQUE (aggregate_id);
            END IF;
        END $$"""
    )


def downgrade() -> None:
    # This uniqueness constraint is part of Base.metadata since revision 001.
    # Removing it here would make the ORM model and database disagree.
    pass
