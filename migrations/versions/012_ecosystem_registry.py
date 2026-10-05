"""Verified ecosystem actors, capabilities and service gaps."""

from alembic import op

revision = "012_ecosystem_registry"
down_revision = "011_case_records"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE IF NOT EXISTS core.ecosystem_records (
        record_id VARCHAR(160) PRIMARY KEY,
        tenant_id VARCHAR(255) NOT NULL,
        record_type VARCHAR(32) NOT NULL,
        status VARCHAR(32) NOT NULL,
        payload JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    op.execute("CREATE INDEX IF NOT EXISTS ecosystem_records_lookup_idx ON core.ecosystem_records(tenant_id, record_type, status, updated_at DESC)")
    op.execute("CREATE INDEX IF NOT EXISTS ecosystem_records_payload_idx ON core.ecosystem_records USING gin(payload)")
    op.execute("ALTER TABLE core.ecosystem_records ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE core.ecosystem_records FROM anon, authenticated")
    op.execute("DROP POLICY IF EXISTS ecosystem_records_owner_isolation ON core.ecosystem_records")
    op.execute("""CREATE POLICY ecosystem_records_owner_isolation ON core.ecosystem_records FOR ALL TO authenticated
        USING (tenant_id = tess.current_user_id()::text OR tenant_id = 'public')
        WITH CHECK (tenant_id = tess.current_user_id()::text OR tenant_id = 'public')""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.ecosystem_records")
