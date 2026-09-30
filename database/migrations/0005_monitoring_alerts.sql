-- Durable monitoring alerts; agents still access this only through the service adapter.
CREATE TABLE IF NOT EXISTS core.monitoring_alerts (
  alert_id VARCHAR(128) PRIMARY KEY,
  severity VARCHAR(32) NOT NULL,
  anomaly_type VARCHAR(64) NOT NULL,
  source VARCHAR(255) NOT NULL,
  message TEXT NOT NULL,
  timestamp TIMESTAMPTZ NOT NULL,
  correlation_id VARCHAR(255) NOT NULL,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS monitoring_alerts_time_idx
  ON core.monitoring_alerts(timestamp DESC);
ALTER TABLE core.monitoring_alerts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE core.monitoring_alerts FROM anon, authenticated;
DROP POLICY IF EXISTS monitoring_alerts_authenticated ON core.monitoring_alerts;
CREATE POLICY monitoring_alerts_authenticated ON core.monitoring_alerts FOR ALL TO authenticated
  USING (true) WITH CHECK (true);
