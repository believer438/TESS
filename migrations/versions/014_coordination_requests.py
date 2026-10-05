"""Durable multi-actor coordination plans and responses."""

from alembic import op

revision = "014_coordination_requests"
down_revision = "013_followup_deadlines"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE IF NOT EXISTS core.coordination_requests (
        request_id VARCHAR(160) PRIMARY KEY,
        user_id VARCHAR(255) NOT NULL,
        case_id VARCHAR(128),
        status VARCHAR(48) NOT NULL,
        payload JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    op.execute("CREATE INDEX IF NOT EXISTS coordination_user_status_idx ON core.coordination_requests(user_id,status,updated_at DESC)")
    op.execute("CREATE INDEX IF NOT EXISTS coordination_case_idx ON core.coordination_requests(case_id) WHERE case_id IS NOT NULL")
    op.execute("ALTER TABLE core.coordination_requests ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE core.coordination_requests FROM anon, authenticated")
    op.execute("DROP POLICY IF EXISTS coordination_owner_isolation ON core.coordination_requests")
    op.execute("""CREATE POLICY coordination_owner_isolation ON core.coordination_requests FOR ALL TO authenticated
        USING (user_id = tess.current_user_id()::text)
        WITH CHECK (user_id = tess.current_user_id()::text)""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.coordination_requests")
