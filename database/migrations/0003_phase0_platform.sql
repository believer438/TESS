-- TESS Phase 0 platform metadata.
-- This migration is append-only and contains no domain credentials or seeds.
-- All critical writes remain idempotent through request_id/idempotency_key.

CREATE TABLE IF NOT EXISTS profiles (
  profile_id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL UNIQUE REFERENCES users(user_id),
  display_name TEXT,
  locale TEXT NOT NULL DEFAULT 'fr-CD',
  timezone TEXT NOT NULL DEFAULT 'Africa/Lubumbashi',
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS devices (
  device_id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(user_id),
  platform TEXT NOT NULL,
  device_public_key_ref TEXT,
  status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'REVOKED', 'PENDING')),
  last_seen_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sessions (
  session_id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(user_id),
  device_id TEXT REFERENCES devices(device_id),
  issuer TEXT NOT NULL,
  access_token_hash TEXT NOT NULL,
  refresh_token_hash TEXT,
  status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'REVOKED', 'EXPIRED')),
  expires_at TIMESTAMPTZ NOT NULL,
  last_used_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS consents (
  consent_id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(user_id),
  purpose TEXT NOT NULL,
  scope JSONB NOT NULL DEFAULT '{}'::jsonb,
  duration TEXT NOT NULL CHECK (duration IN ('PERMANENT', 'TEMPORARY', 'ONE_TIME', 'OPERATIONAL')),
  status TEXT NOT NULL CHECK (status IN ('GRANTED', 'REVOKED', 'EXPIRED')),
  granted_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at TIMESTAMPTZ,
  revoked_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS permissions (
  permission_id TEXT PRIMARY KEY,
  subject_type TEXT NOT NULL CHECK (subject_type IN ('USER', 'ROLE', 'AGENT', 'SERVICE')),
  subject_id TEXT NOT NULL,
  resource_type TEXT NOT NULL,
  action TEXT NOT NULL,
  conditions JSONB NOT NULL DEFAULT '{}'::jsonb,
  effect TEXT NOT NULL CHECK (effect IN ('ALLOW', 'DENY')),
  status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'REVOKED')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (subject_type, subject_id, resource_type, action)
);

CREATE TABLE IF NOT EXISTS policies (
  policy_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  version TEXT NOT NULL,
  priority INTEGER NOT NULL DEFAULT 100,
  rules JSONB NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('DRAFT', 'ACTIVE', 'DISABLED')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (name, version)
);

CREATE TABLE IF NOT EXISTS approvals (
  approval_id TEXT PRIMARY KEY,
  mission_id TEXT NOT NULL REFERENCES missions(mission_id),
  requested_by TEXT NOT NULL,
  required_role TEXT,
  status TEXT NOT NULL CHECK (status IN ('PENDING', 'APPROVED', 'DENIED', 'EXPIRED')),
  decision_reason TEXT,
  decided_by TEXT,
  requested_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  decided_at TIMESTAMPTZ,
  expires_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS agent_health (
  agent_id TEXT PRIMARY KEY REFERENCES agent_registry(agent_id),
  status TEXT NOT NULL CHECK (status IN ('ONLINE', 'DEGRADED', 'OFFLINE', 'DISABLED', 'MAINTENANCE')),
  active_tasks INTEGER NOT NULL DEFAULT 0 CHECK (active_tasks >= 0),
  latency_ms NUMERIC,
  error_rate NUMERIC,
  last_heartbeat TIMESTAMPTZ,
  observed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS tool_calls (
  tool_call_id TEXT PRIMARY KEY,
  mission_id TEXT REFERENCES missions(mission_id),
  task_id TEXT REFERENCES tasks(task_id),
  tool_id TEXT NOT NULL REFERENCES tool_registry(tool_id),
  request_id TEXT NOT NULL,
  correlation_id TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('PROPOSED', 'AUTHORIZED', 'RUNNING', 'VERIFIED', 'REJECTED', 'FAILED')),
  input_hash TEXT NOT NULL,
  output_hash TEXT,
  verification_ref TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  completed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS integration_requests (
  integration_request_id TEXT PRIMARY KEY,
  integration_id TEXT NOT NULL REFERENCES integration_registry(integration_id),
  request_id TEXT NOT NULL,
  correlation_id TEXT NOT NULL,
  operation TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('PENDING', 'SENT', 'CONFIRMED', 'REJECTED', 'TIMEOUT', 'UNKNOWN')),
  external_reference TEXT,
  response_hash TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS outbox_events (
  outbox_id TEXT PRIMARY KEY,
  event_id TEXT NOT NULL UNIQUE REFERENCES events(event_id),
  status TEXT NOT NULL CHECK (status IN ('PENDING', 'PUBLISHED', 'FAILED', 'DEAD_LETTER')),
  attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  next_attempt_at TIMESTAMPTZ,
  last_error_code TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  published_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS dead_letter_jobs (
  job_id TEXT PRIMARY KEY,
  queue_name TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  payload_hash TEXT NOT NULL,
  failure_code TEXT NOT NULL,
  attempts INTEGER NOT NULL CHECK (attempts > 0),
  status TEXT NOT NULL CHECK (status IN ('OPEN', 'REPLAYED', 'DISCARDED')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  resolved_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS memory_partitions (
  memory_id TEXT PRIMARY KEY,
  owner_type TEXT NOT NULL CHECK (owner_type IN ('USER', 'CONVERSATION', 'MISSION', 'ORGANIZATION', 'CITY', 'LEGAL', 'DEVICE')),
  owner_id TEXT NOT NULL,
  memory_type TEXT NOT NULL,
  content_ref TEXT NOT NULL,
  sensitivity TEXT NOT NULL CHECK (sensitivity IN ('PUBLIC', 'PRIVATE', 'RESTRICTED', 'SENSITIVE')),
  source_ref TEXT,
  expires_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS sessions_access_hash_idx ON sessions (access_token_hash);
CREATE INDEX IF NOT EXISTS consents_user_status_idx ON consents (user_id, status, expires_at);
CREATE INDEX IF NOT EXISTS approvals_mission_status_idx ON approvals (mission_id, status);
CREATE INDEX IF NOT EXISTS tool_calls_correlation_idx ON tool_calls (correlation_id, created_at DESC);
CREATE INDEX IF NOT EXISTS integration_requests_correlation_idx ON integration_requests (correlation_id, created_at DESC);
CREATE INDEX IF NOT EXISTS outbox_pending_idx ON outbox_events (status, next_attempt_at);
CREATE INDEX IF NOT EXISTS memory_owner_idx ON memory_partitions (owner_type, owner_id, memory_type);