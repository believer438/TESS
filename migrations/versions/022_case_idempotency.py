"""Prevent concurrent duplicate case creation for an idempotency key."""

from alembic import op


revision = "022_case_idempotency"
down_revision = "021_followup_idempotency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing collisions need an explicit domain decision. Do not silently
    # delete or merge user cases while applying a schema migration.
    op.execute(
        """DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM core.case_records
                WHERE payload ->> 'dedupe_key' IS NOT NULL
                  AND status IN (
                      'DRAFT', 'NEEDS_INFORMATION', 'AWAITING_CONFIRMATION',
                      'ASSIGNED', 'ESCALATED', 'REOPENED', 'RUNNING',
                      'UNAVAILABLE', 'FAILED'
                  )
                GROUP BY user_id, (payload ->> 'dedupe_key')
                HAVING COUNT(*) > 1
            ) THEN
                RAISE EXCEPTION
                    'Duplicate active case idempotency keys exist; resolve them before migration 022';
            END IF;
        END $$"""
    )
    op.execute(
        """CREATE UNIQUE INDEX IF NOT EXISTS case_records_dedupe_unique_idx
        ON core.case_records(user_id, (payload ->> 'dedupe_key'))
        WHERE payload ->> 'dedupe_key' IS NOT NULL
          AND status IN (
              'DRAFT', 'NEEDS_INFORMATION', 'AWAITING_CONFIRMATION',
              'ASSIGNED', 'ESCALATED', 'REOPENED', 'RUNNING',
              'UNAVAILABLE', 'FAILED'
          )"""
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS core.case_records_dedupe_unique_idx")
