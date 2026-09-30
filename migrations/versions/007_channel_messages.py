"""Idempotence durable des messages entrants multicanaux."""

from alembic import op

revision = "007_channel_messages"
down_revision = "006_monitoring_alerts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS core.channel_messages (
        dedupe_key VARCHAR(512) PRIMARY KEY,
        provider VARCHAR(64) NOT NULL,
        channel VARCHAR(32) NOT NULL,
        external_message_id VARCHAR(256) NOT NULL,
        sender VARCHAR(256) NOT NULL,
        payload JSONB NOT NULL DEFAULT '{}'::jsonb,
        received_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )"""
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS channel_messages_received_idx "
        "ON core.channel_messages(received_at DESC)"
    )
    op.execute("ALTER TABLE core.channel_messages ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE core.channel_messages FROM anon, authenticated")
    op.execute("DROP POLICY IF EXISTS channel_messages_authenticated ON core.channel_messages")
    op.execute(
        "CREATE POLICY channel_messages_authenticated ON core.channel_messages "
        "FOR ALL TO authenticated USING (true) WITH CHECK (true)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.channel_messages")
