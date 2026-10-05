"""Persistance PostgreSQL des suivis, notifications et préférences utilisateur."""

from alembic import op


# Keep the revision identifier within Alembic's default version table width
# (VARCHAR(32)); the descriptive filename remains unchanged.
revision = "009_followups_prefs"
down_revision = "008_iot_readings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS core.follow_ups (
        follow_up_id VARCHAR(128) PRIMARY KEY,
        user_id VARCHAR(255) NOT NULL,
        mission_id VARCHAR(128), task_id VARCHAR(128),
        description TEXT NOT NULL,
        watch_events JSONB NOT NULL DEFAULT '[]'::jsonb,
        status VARCHAR(32) NOT NULL,
        triggered_at TIMESTAMPTZ, last_event_id VARCHAR(128),
        last_event_type VARCHAR(128), result JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )"""
    )
    op.execute("CREATE INDEX IF NOT EXISTS follow_ups_user_status_idx ON core.follow_ups(user_id, status, updated_at DESC)")
    op.execute("CREATE INDEX IF NOT EXISTS follow_ups_mission_idx ON core.follow_ups(mission_id) WHERE mission_id IS NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS follow_ups_task_idx ON core.follow_ups(task_id) WHERE task_id IS NOT NULL")

    op.execute(
        """CREATE TABLE IF NOT EXISTS core.notifications (
        notification_id VARCHAR(128) PRIMARY KEY,
        user_id VARCHAR(255) NOT NULL,
        title VARCHAR(200) NOT NULL, body TEXT NOT NULL,
        kind VARCHAR(64) NOT NULL, source_event_id VARCHAR(128) NOT NULL,
        status VARCHAR(32) NOT NULL DEFAULT 'UNREAD', read_at TIMESTAMPTZ,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )"""
    )
    # Revision 001 creates this ORM table without a creation timestamp.  The
    # migration contract needs one for ordering, so complete it additively
    # before creating the index.
    op.execute("ALTER TABLE core.notifications ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT now()")
    op.execute("CREATE INDEX IF NOT EXISTS notifications_user_status_idx ON core.notifications(user_id, status, created_at DESC)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS notifications_source_event_idx ON core.notifications(user_id, source_event_id)")

    op.execute(
        """CREATE TABLE IF NOT EXISTS core.user_preferences (
        user_id VARCHAR(255) NOT NULL,
        preference_key VARCHAR(128) NOT NULL,
        value JSONB NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (user_id, preference_key)
    )"""
    )

    for table in ("follow_ups", "notifications", "user_preferences"):
        op.execute(f"ALTER TABLE core.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON TABLE core.{table} FROM anon, authenticated")
        op.execute(f"DROP POLICY IF EXISTS {table}_owner_isolation ON core.{table}")
        op.execute(
            f"CREATE POLICY {table}_owner_isolation ON core.{table} FOR ALL TO authenticated "
            "USING (user_id = tess.current_user_id()::text) "
            "WITH CHECK (user_id = tess.current_user_id()::text)"
        )


def downgrade() -> None:
    for table in ("user_preferences", "notifications", "follow_ups"):
        op.execute(f"DROP TABLE IF EXISTS core.{table}")
