"""Persistance durable des alertes de surveillance."""

from alembic import op

revision = "006_monitoring_alerts"
down_revision = "005_reminders_learning"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS core.monitoring_alerts (
        alert_id VARCHAR(128) PRIMARY KEY,
        severity VARCHAR(32) NOT NULL,
        anomaly_type VARCHAR(64) NOT NULL,
        source VARCHAR(255) NOT NULL,
        message TEXT NOT NULL,
        timestamp TIMESTAMPTZ NOT NULL,
        correlation_id VARCHAR(255) NOT NULL,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb
    )"""
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS monitoring_alerts_time_idx "
        "ON core.monitoring_alerts(timestamp DESC)"
    )
    op.execute("ALTER TABLE core.monitoring_alerts ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE core.monitoring_alerts FROM anon, authenticated")
    op.execute("DROP POLICY IF EXISTS monitoring_alerts_authenticated ON core.monitoring_alerts")
    op.execute(
        "CREATE POLICY monitoring_alerts_authenticated ON core.monitoring_alerts "
        "FOR ALL TO authenticated USING (true) WITH CHECK (true)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.monitoring_alerts")
