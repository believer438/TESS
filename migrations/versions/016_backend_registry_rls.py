"""Harden backend-only registry and provider configuration tables with RLS."""

from alembic import op


revision = "016_backend_registry_rls"
down_revision = "015_situation_states"
branch_labels = None
depends_on = None


_TABLES = (
    "agent_records",
    "tool_records",
    "workflow_records",
    "model_provider_configs",
)


def upgrade() -> None:
    for table in _TABLES:
        op.execute(f"ALTER TABLE core.{table} ENABLE ROW LEVEL SECURITY")
        # These registries are backend-only. No public policy is intentional;
        # the server-side database role is the sole access path.
        op.execute(f"REVOKE ALL ON TABLE core.{table} FROM anon, authenticated")


def downgrade() -> None:
    for table in _TABLES:
        op.execute(f"ALTER TABLE core.{table} DISABLE ROW LEVEL SECURITY")
