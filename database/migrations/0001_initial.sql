-- TESS Phase 0 foundation
-- Application-generated IDs are used so the migration does not require
-- extensions or a provider-specific UUID generator.

CREATE TABLE users (
  user_id TEXT PRIMARY KEY,
  external_subject TEXT UNIQUE,
  status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'SUSPENDED', 'DELETED')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE organizations (
  organization_id TEXT PRIMARY KEY,
  organization_type TEXT NOT NULL,
  name TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'SUSPENDED', 'PENDING')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE organization_members (
  organization_id TEXT NOT NULL REFERENCES organizations(organization_id),
  user_id TEXT NOT NULL REFERENCES users(user_id),
  role TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (organization_id, user_id)
);

CREATE TABLE missions (
  mission_id TEXT PRIMARY KEY,
  requester_user_id TEXT NOT NULL REFERENCES users(user_id),
  goal TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN (
    'CREATED', 'CLASSIFIED', 'PLANNED', 'WAITING_APPROVAL', 'AUTHORIZED',
    'RUNNING', 'WAITING_EXTERNAL_SERVICE', 'WAITING_HUMAN', 'COMPLETED',
    'FAILED', 'CANCELLED', 'EXPIRED'
  )),
  risk_level TEXT NOT NULL CHECK (risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
  priority TEXT NOT NULL CHECK (priority IN ('LOW', 'NORMAL', 'HIGH', 'CRITICAL')),
  context JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE tasks (
  task_id TEXT PRIMARY KEY,
  mission_id TEXT NOT NULL REFERENCES missions(mission_id),
  capability TEXT NOT NULL,
  assigned_agent TEXT,
  status TEXT NOT NULL CHECK (status IN (
    'PENDING', 'RUNNING', 'WAITING_APPROVAL', 'WAITING_EXTERNAL',
    'SUCCESS', 'FAILED', 'CANCELLED', 'UNKNOWN'
  )),
  priority TEXT NOT NULL CHECK (priority IN ('LOW', 'NORMAL', 'HIGH', 'CRITICAL')),
  timeout_ms INTEGER NOT NULL CHECK (timeout_ms > 0),
  retry_policy JSONB NOT NULL DEFAULT '{}'::jsonb,
  input JSONB NOT NULL DEFAULT '{}'::jsonb,
  result JSONB,
  error JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE task_dependencies (
  task_id TEXT NOT NULL REFERENCES tasks(task_id),
  depends_on_task_id TEXT NOT NULL REFERENCES tasks(task_id),
  PRIMARY KEY (task_id, depends_on_task_id),
  CHECK (task_id <> depends_on_task_id)
);

CREATE TABLE idempotency_keys (
  idempotency_key TEXT PRIMARY KEY,
  scope TEXT NOT NULL,
  request_id TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('PENDING', 'SUCCESS', 'FAILED')),
  response_hash TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at TIMESTAMPTZ
);

CREATE TABLE agent_registry (
  agent_id TEXT PRIMARY KEY,
  version TEXT NOT NULL,
  manifest JSONB NOT NULL,
  availability TEXT NOT NULL CHECK (availability IN (
    'ONLINE', 'DEGRADED', 'OFFLINE', 'DISABLED', 'MAINTENANCE'
  )),
  last_heartbeat TIMESTAMPTZ,
  registered_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE tool_registry (
  tool_id TEXT PRIMARY KEY,
  version TEXT NOT NULL,
  manifest JSONB NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('ENABLED', 'DISABLED', 'DEPRECATED')),
  registered_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE integration_registry (
  integration_id TEXT PRIMARY KEY,
  version TEXT NOT NULL,
  mode TEXT NOT NULL CHECK (mode IN ('MOCK', 'SANDBOX', 'PRODUCTION')),
  status TEXT NOT NULL CHECK (status IN (
    'CONNECTED', 'SANDBOX', 'DISCONNECTED', 'DEGRADED', 'DISABLED'
  )),
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE events (
  event_id TEXT PRIMARY KEY,
  event_type TEXT NOT NULL,
  version INTEGER NOT NULL CHECK (version > 0),
  producer TEXT NOT NULL,
  correlation_id TEXT NOT NULL,
  causation_id TEXT,
  mission_id TEXT REFERENCES missions(mission_id),
  task_id TEXT REFERENCES tasks(task_id),
  payload JSONB NOT NULL,
  occurred_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE audit_logs (
  audit_id TEXT PRIMARY KEY,
  actor_type TEXT NOT NULL,
  actor_id TEXT,
  action TEXT NOT NULL,
  resource_type TEXT NOT NULL,
  resource_id TEXT,
  agent_id TEXT,
  tool_id TEXT,
  policy_id TEXT,
  authorization_id TEXT,
  result_status TEXT NOT NULL,
  reason TEXT,
  request_id TEXT NOT NULL,
  correlation_id TEXT NOT NULL,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX missions_requester_status_idx
  ON missions (requester_user_id, status, updated_at DESC);
CREATE INDEX tasks_mission_status_idx
  ON tasks (mission_id, status, updated_at DESC);
CREATE INDEX events_correlation_time_idx
  ON events (correlation_id, occurred_at DESC);
CREATE INDEX audit_resource_time_idx
  ON audit_logs (resource_type, resource_id, created_at DESC);
CREATE INDEX idempotency_scope_expiry_idx
  ON idempotency_keys (scope, expires_at);
