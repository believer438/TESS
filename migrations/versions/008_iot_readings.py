"""Persistance des lectures IoT urbaines validées."""

from alembic import op

revision = "008_iot_readings"
down_revision = "007_channel_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS core.iot_readings (
        reading_id VARCHAR(128) PRIMARY KEY,
        sensor_id VARCHAR(128) NOT NULL,
        kind VARCHAR(64) NOT NULL,
        value DOUBLE PRECISION NOT NULL,
        unit VARCHAR(32) NOT NULL,
        observed_at TIMESTAMPTZ NOT NULL,
        latitude DOUBLE PRECISION,
        longitude DOUBLE PRECISION,
        source VARCHAR(128) NOT NULL,
        confidence DOUBLE PRECISION NOT NULL,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb
    )"""
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS iot_readings_observed_idx "
        "ON core.iot_readings(observed_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS iot_readings_sensor_idx "
        "ON core.iot_readings(sensor_id, observed_at DESC)"
    )
    op.execute("ALTER TABLE core.iot_readings ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE core.iot_readings FROM anon, authenticated")
    op.execute("DROP POLICY IF EXISTS iot_readings_authenticated ON core.iot_readings")
    op.execute(
        "CREATE POLICY iot_readings_authenticated ON core.iot_readings "
        "FOR ALL TO authenticated USING (true) WITH CHECK (true)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.iot_readings")
