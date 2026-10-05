"""Case-aware follow-up deadlines for the Core watcher."""

from alembic import op

revision = "013_followup_deadlines"
down_revision = "012_ecosystem_registry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE core.follow_ups ADD COLUMN IF NOT EXISTS case_id VARCHAR(128)")
    op.execute("ALTER TABLE core.follow_ups ADD COLUMN IF NOT EXISTS session_id VARCHAR(128)")
    op.execute("ALTER TABLE core.follow_ups ADD COLUMN IF NOT EXISTS due_at TIMESTAMPTZ")
    op.execute("CREATE INDEX IF NOT EXISTS follow_ups_due_idx ON core.follow_ups(status, due_at) WHERE due_at IS NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS follow_ups_case_idx ON core.follow_ups(case_id) WHERE case_id IS NOT NULL")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS core.follow_ups_due_idx")
    op.execute("DROP INDEX IF EXISTS core.follow_ups_case_idx")
    op.execute("ALTER TABLE core.follow_ups DROP COLUMN IF EXISTS due_at")
    op.execute("ALTER TABLE core.follow_ups DROP COLUMN IF EXISTS session_id")
    op.execute("ALTER TABLE core.follow_ups DROP COLUMN IF EXISTS case_id")
