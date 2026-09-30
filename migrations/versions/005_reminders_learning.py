"""Persistance durable des rappels et de l'apprentissage gouverné."""

from alembic import op

revision = "005_reminders_learning"
down_revision = "004_runtime_platform"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS core.reminders (
        reminder_id VARCHAR(128) PRIMARY KEY,
        user_id VARCHAR(255) NOT NULL,
        status VARCHAR(32) NOT NULL,
        due_at TIMESTAMPTZ NOT NULL,
        payload JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )"""
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS reminders_user_due_idx "
        "ON core.reminders(user_id, status, due_at)"
    )
    op.execute(
        """CREATE TABLE IF NOT EXISTS core.learning_feedback (
        record_id VARCHAR(128) PRIMARY KEY,
        user_id VARCHAR(255) NOT NULL,
        payload JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )"""
    )
    op.execute(
        """CREATE TABLE IF NOT EXISTS core.learning_knowledge (
        record_id VARCHAR(128) PRIMARY KEY,
        user_id VARCHAR(255),
        payload JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )"""
    )
    op.execute(
        "ALTER TABLE core.reminders ENABLE ROW LEVEL SECURITY"
    )
    op.execute("ALTER TABLE core.learning_feedback ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE core.learning_knowledge ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE core.reminders, core.learning_feedback, core.learning_knowledge FROM anon, authenticated")
    op.execute("DROP POLICY IF EXISTS reminders_owner_isolation ON core.reminders")
    op.execute(
        "CREATE POLICY reminders_owner_isolation ON core.reminders FOR ALL TO authenticated "
        "USING (user_id = tess.current_user_id()::text) WITH CHECK (user_id = tess.current_user_id()::text)"
    )
    op.execute("DROP POLICY IF EXISTS learning_feedback_owner_isolation ON core.learning_feedback")
    op.execute(
        "CREATE POLICY learning_feedback_owner_isolation ON core.learning_feedback FOR ALL TO authenticated "
        "USING (user_id = tess.current_user_id()::text) WITH CHECK (user_id = tess.current_user_id()::text)"
    )
    op.execute("DROP POLICY IF EXISTS learning_knowledge_read_isolation ON core.learning_knowledge")
    op.execute(
        "CREATE POLICY learning_knowledge_read_isolation ON core.learning_knowledge FOR SELECT TO authenticated "
        "USING (user_id IS NULL OR user_id = tess.current_user_id()::text)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.learning_knowledge")
    op.execute("DROP TABLE IF EXISTS core.learning_feedback")
    op.execute("DROP TABLE IF EXISTS core.reminders")
