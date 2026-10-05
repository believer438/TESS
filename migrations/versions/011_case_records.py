"""Persist conversation cases used by the cognitive intake loop."""

from alembic import op


revision = "011_case_records"
down_revision = "010_pgvector_memory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS core.case_records (
        case_id VARCHAR(128) PRIMARY KEY,
        user_id VARCHAR(255) NOT NULL,
        session_id VARCHAR(255) NOT NULL,
        status VARCHAR(32) NOT NULL,
        payload JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )"""
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS case_records_pending_idx "
        "ON core.case_records(user_id, session_id, status, updated_at DESC)"
    )
    op.execute("ALTER TABLE core.case_records ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE core.case_records FROM anon, authenticated")
    op.execute("DROP POLICY IF EXISTS case_records_owner_isolation ON core.case_records")
    op.execute(
        """CREATE POLICY case_records_owner_isolation
        ON core.case_records FOR ALL TO authenticated
        USING (user_id = tess.current_user_id()::text)
        WITH CHECK (user_id = tess.current_user_id()::text)"""
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.case_records")
