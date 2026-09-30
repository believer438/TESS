"""Runtime durable TESS : registries, memory, jobs, outbox, webhooks, lineage and RLS."""

from alembic import op

revision = "004_runtime_platform"
down_revision = "003_runtime_tables"
branch_labels = None
depends_on = None


def _table(sql: str) -> None:
    op.execute(sql)


def upgrade() -> None:
    _table("CREATE SCHEMA IF NOT EXISTS tess")
    _table("""CREATE OR REPLACE FUNCTION tess.current_user_id() RETURNS uuid
    LANGUAGE sql STABLE SECURITY INVOKER AS $$
      SELECT CASE WHEN current_setting('request.jwt.claim.sub', true) ~
        '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
        THEN current_setting('request.jwt.claim.sub', true)::uuid ELSE NULL END
    $$""")
    _table("""CREATE OR REPLACE FUNCTION tess.current_tenant_id() RETURNS uuid
    LANGUAGE sql STABLE SECURITY INVOKER AS $$
      SELECT CASE WHEN claim ~
        '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
        THEN claim::uuid ELSE NULL END
      FROM (SELECT COALESCE(
        NULLIF(current_setting('request.jwt.claim.tenant_id', true), ''),
        NULLIF(current_setting('request.jwt.claim.oid', true), '')
      ) AS claim) claims
    $$""")

    _table("""CREATE TABLE IF NOT EXISTS core.agent_records (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), agent_id varchar(128) NOT NULL,
      version varchar(32) NOT NULL, status varchar(32) NOT NULL DEFAULT 'ENABLED',
      definition jsonb NOT NULL DEFAULT '{}'::jsonb, checksum varchar(128) NOT NULL,
      enabled boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE(agent_id, version)
    )""")
    _table("""CREATE TABLE IF NOT EXISTS core.tool_records (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tool_id varchar(128) NOT NULL,
      version varchar(32) NOT NULL, definition jsonb NOT NULL DEFAULT '{}'::jsonb,
      checksum varchar(128) NOT NULL, enabled boolean NOT NULL DEFAULT true,
      created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE(tool_id, version)
    )""")
    _table("""CREATE TABLE IF NOT EXISTS core.workflow_records (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), workflow_id varchar(128) NOT NULL,
      version varchar(32) NOT NULL, status varchar(32) NOT NULL DEFAULT 'ACTIVE',
      definition jsonb NOT NULL DEFAULT '{}'::jsonb, checksum varchar(128) NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE(workflow_id, version)
    )""")
    _table("""CREATE TABLE IF NOT EXISTS core.model_provider_configs (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), provider varchar(64) NOT NULL,
      model varchar(128) NOT NULL, purpose varchar(64) NOT NULL DEFAULT 'general',
      secret_ref varchar(255), endpoint varchar(1024), configuration jsonb NOT NULL DEFAULT '{}'::jsonb,
      enabled boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE(provider, model)
    )""")
    _table("""CREATE TABLE IF NOT EXISTS core.memory_partitions (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL,
      scope varchar(32) NOT NULL, scope_id varchar(255) NOT NULL, retention_days integer,
      encrypted boolean NOT NULL DEFAULT true, poisoned boolean NOT NULL DEFAULT false,
      created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE(tenant_id, scope, scope_id)
    )""")
    _table("ALTER TABLE core.memory_records ADD COLUMN IF NOT EXISTS partition_id uuid")
    _table("ALTER TABLE core.memory_records ADD COLUMN IF NOT EXISTS content_hash varchar(128)")
    _table("ALTER TABLE core.memory_records ADD COLUMN IF NOT EXISTS confidence double precision")
    _table("ALTER TABLE core.memory_records ADD COLUMN IF NOT EXISTS supersedes_id uuid")
    _table("ALTER TABLE core.memory_records ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now()")
    _table("ALTER TABLE core.task_runs ADD COLUMN IF NOT EXISTS mission_id uuid")
    _table("ALTER TABLE core.task_runs ADD COLUMN IF NOT EXISTS input_payload jsonb NOT NULL DEFAULT '{}'::jsonb")
    _table("ALTER TABLE core.task_runs ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now()")

    _table("""CREATE TABLE IF NOT EXISTS core.outbox_events (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid, event_type varchar(128) NOT NULL,
      aggregate_type varchar(128) NOT NULL, aggregate_id varchar(128) NOT NULL,
      payload jsonb NOT NULL DEFAULT '{}'::jsonb, status varchar(32) NOT NULL DEFAULT 'PENDING',
      attempts integer NOT NULL DEFAULT 0, next_attempt_at timestamptz, published_at timestamptz, last_error text,
      created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
    )""")
    _table("""CREATE TABLE IF NOT EXISTS core.dead_letter_jobs (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid, job_type varchar(128) NOT NULL,
      payload jsonb NOT NULL DEFAULT '{}'::jsonb, failure_reason text NOT NULL, attempts integer NOT NULL DEFAULT 0,
      resolved_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
    )""")
    _table("""CREATE TABLE IF NOT EXISTS core.webhook_deliveries (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid, provider varchar(64) NOT NULL,
      external_event_id varchar(255) NOT NULL, signature_valid boolean NOT NULL DEFAULT false,
      status varchar(32) NOT NULL DEFAULT 'RECEIVED', payload_hash varchar(128) NOT NULL,
      payload jsonb NOT NULL DEFAULT '{}'::jsonb, processed_at timestamptz,
      created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE(provider, external_event_id)
    )""")
    _table("""CREATE TABLE IF NOT EXISTS core.data_lineage (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid, correlation_id varchar(128) NOT NULL,
      source_type varchar(64) NOT NULL, source_id varchar(255) NOT NULL, agent_id varchar(128), tool_id varchar(128),
      model_provider varchar(64), model_name varchar(128), prompt_version varchar(64), workflow_id varchar(128),
      metadata jsonb NOT NULL DEFAULT '{}'::jsonb, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
    )""")
    _table("""CREATE TABLE IF NOT EXISTS core.feature_flags (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid, flag_key varchar(128) NOT NULL,
      enabled boolean NOT NULL DEFAULT false, rollout_percent integer NOT NULL DEFAULT 0 CHECK (rollout_percent BETWEEN 0 AND 100),
      configuration jsonb NOT NULL DEFAULT '{}'::jsonb, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE(tenant_id, flag_key)
    )""")

    for statement in (
        "CREATE INDEX IF NOT EXISTS agent_records_id_idx ON core.agent_records(agent_id, enabled)",
        "CREATE INDEX IF NOT EXISTS tool_records_id_idx ON core.tool_records(tool_id, enabled)",
        "CREATE INDEX IF NOT EXISTS workflow_records_id_idx ON core.workflow_records(workflow_id, status)",
        "CREATE INDEX IF NOT EXISTS memory_records_scope_idx ON core.memory_records(tenant_id, partition_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS outbox_pending_idx ON core.outbox_events(status, created_at)",
        "CREATE INDEX IF NOT EXISTS dlq_unresolved_idx ON core.dead_letter_jobs(resolved_at, created_at)",
        "CREATE INDEX IF NOT EXISTS lineage_corr_idx ON core.data_lineage(tenant_id, correlation_id, created_at)",
    ):
        _table(statement)

    # Defense in depth for Supabase/PostgREST. service_role remains able to operate
    # server-side; anon/authenticated receive no rows without request context.
    for table in ("memory_partitions", "memory_records", "task_runs", "outbox_events", "dead_letter_jobs", "webhook_deliveries", "data_lineage", "feature_flags"):
        _table(f"ALTER TABLE core.{table} ENABLE ROW LEVEL SECURITY")
        _table(f"REVOKE ALL ON TABLE core.{table} FROM anon, authenticated")
        _table(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON core.{table}")
        _table(f"CREATE POLICY {table}_tenant_isolation ON core.{table} FOR ALL TO authenticated USING (tenant_id = tess.current_tenant_id()) WITH CHECK (tenant_id = tess.current_tenant_id())")

    # Existing user-owned records are protected too; authenticated alone is not
    # authorization and never grants cross-user access.
    existing_policies = {
        "identity.users": "id = tess.current_user_id()",
        "identity.profiles": "user_id = tess.current_user_id()",
        "identity.sessions": "user_id = tess.current_user_id()",
        "identity.devices": "user_id = tess.current_user_id()",
        "identity.consents": "user_id = tess.current_user_id()",
        "identity.connected_accounts": "user_id = tess.current_user_id()",
        "core.conversations": "user_id = tess.current_user_id()",
        "core.missions": "user_id = tess.current_user_id()",
        "core.messages": "conversation_id IN (SELECT id FROM core.conversations WHERE user_id = tess.current_user_id())",
        "core.tasks": "mission_id IN (SELECT id FROM core.missions WHERE user_id = tess.current_user_id())",
        "core.events": "mission_id IN (SELECT id FROM core.missions WHERE user_id = tess.current_user_id())",
        "legal.cases": "user_id = tess.current_user_id()",
        "commerce.orders": "user_id = tess.current_user_id()",
    }
    for qualified, predicate in existing_policies.items():
        schema, table = qualified.split(".")
        policy_name = f"{table}_owner_isolation"
        _table(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
        _table(f"REVOKE ALL ON TABLE {qualified} FROM anon, authenticated")
        _table(f"DROP POLICY IF EXISTS {policy_name} ON {qualified}")
        _table(f"CREATE POLICY {policy_name} ON {qualified} FOR ALL TO authenticated USING ({predicate}) WITH CHECK ({predicate})")

    _table("ALTER TABLE audit.audit_logs ENABLE ROW LEVEL SECURITY")
    _table("REVOKE ALL ON TABLE audit.audit_logs FROM anon, authenticated")
    _table("DROP POLICY IF EXISTS audit_append_only_service ON audit.audit_logs")
    _table("CREATE POLICY audit_append_only_service ON audit.audit_logs FOR INSERT TO authenticated WITH CHECK (who = 'user:' || tess.current_user_id()::text)")
    _table("REVOKE UPDATE, DELETE ON audit.audit_logs FROM authenticated, anon")


def downgrade() -> None:
    for table in ("feature_flags", "data_lineage", "webhook_deliveries", "dead_letter_jobs", "outbox_events", "memory_partitions", "model_provider_configs", "workflow_records", "tool_records", "agent_records"):
        _table(f"DROP TABLE IF EXISTS core.{table} CASCADE")
    for table, column in (("task_runs", "mission_id"), ("task_runs", "input_payload"), ("task_runs", "updated_at"), ("memory_records", "partition_id"), ("memory_records", "content_hash"), ("memory_records", "confidence"), ("memory_records", "supersedes_id"), ("memory_records", "updated_at")):
        _table(f"ALTER TABLE IF EXISTS core.{table} DROP COLUMN IF EXISTS {column}")
    _table("DROP FUNCTION IF EXISTS tess.current_user_id()")
    _table("DROP FUNCTION IF EXISTS tess.current_tenant_id()")
    _table("DROP SCHEMA IF EXISTS tess")
