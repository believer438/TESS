-- Durable idempotence for signed inbound channel messages.
CREATE TABLE IF NOT EXISTS core.channel_messages (
  dedupe_key VARCHAR(512) PRIMARY KEY,
  provider VARCHAR(64) NOT NULL,
  channel VARCHAR(32) NOT NULL,
  external_message_id VARCHAR(256) NOT NULL,
  sender VARCHAR(256) NOT NULL,
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  received_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS channel_messages_received_idx
  ON core.channel_messages(received_at DESC);
ALTER TABLE core.channel_messages ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE core.channel_messages FROM anon, authenticated;
DROP POLICY IF EXISTS channel_messages_authenticated ON core.channel_messages;
CREATE POLICY channel_messages_authenticated ON core.channel_messages FOR ALL TO authenticated
  USING (true) WITH CHECK (true);
