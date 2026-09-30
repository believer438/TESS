# Database and Migrations

Alembic revisions `001` and `002` establish schemas and audit history. Revision `003` adds tenant-scoped memory records and idempotent task runs. Revision `004` adds the durable runtime platform: versioned agent/tool/workflow registries, provider references, memory partitions, outbox and dead-letter queues, webhook replay protection, data lineage and feature flags.

Supabase is used as PostgreSQL, not as a replacement for TESS authorization; every query must carry tenant/user scope. Revision `004` enables RLS for tenant/user-owned tables, installs defensive JWT claim helpers, revokes direct `anon`/`authenticated` table access for backend-owned data, and keeps service credentials server-side. The service role bypasses RLS by design and must never be exposed to a client.

`DATABASE_URL` is preferred for Supabase pooler connections. Local development uses `TESS_DB_*`. No secret belongs in source control or logs. The migrations are additive on upgrade; `004` only removes its own columns on downgrade and preserves the base runtime tables from `003`.

Operational tables are intentionally backend-only. API handlers should use the application service layer, which validates identity, tenant, permissions, idempotency keys and audit context before touching the database. Before production, run the generated SQL against a disposable Supabase project and add pgTAP allow/deny tests for each exposed role.
