"""Persist the normalized Situation State projection for cases."""

from alembic import op


revision = "015_situation_states"
down_revision = "014_coordination_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS core.situation_states (
        situation_id VARCHAR(160) PRIMARY KEY,
        case_id VARCHAR(128) NOT NULL,
        user_id VARCHAR(255) NOT NULL,
        session_id VARCHAR(255) NOT NULL,
        status VARCHAR(64) NOT NULL,
        payload JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT situation_states_case_user_unique UNIQUE (case_id, user_id)
    )"""
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS situation_states_user_status_idx "
        "ON core.situation_states(user_id, status, updated_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS situation_states_session_idx "
        "ON core.situation_states(user_id, session_id, updated_at DESC)"
    )
    op.execute("ALTER TABLE core.situation_states ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE core.situation_states FROM anon, authenticated")
    op.execute("DROP POLICY IF EXISTS situation_states_owner_isolation ON core.situation_states")
    op.execute(
        """CREATE POLICY situation_states_owner_isolation
        ON core.situation_states FOR ALL TO authenticated
        USING (user_id = tess.current_user_id()::text)
        WITH CHECK (user_id = tess.current_user_id()::text)"""
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.situation_states")
