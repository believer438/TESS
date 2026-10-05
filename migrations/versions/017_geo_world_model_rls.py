"""Protect the persistent geo/world model behind the TESS backend boundary."""

from alembic import op


revision = "017_geo_world_model_rls"
down_revision = "016_backend_registry_rls"
branch_labels = None
depends_on = None


_GEO_TABLES = ("places", "roads", "buildings", "landmarks", "observations")


def upgrade() -> None:
    """Keep geo data server-side; clients must use the authorized API."""
    for table in _GEO_TABLES:
        op.execute(f"ALTER TABLE geo.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON TABLE geo.{table} FROM anon, authenticated")
        op.execute(f"DROP POLICY IF EXISTS {table}_backend_only ON geo.{table}")


def downgrade() -> None:
    for table in _GEO_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {table}_backend_only ON geo.{table}")
        op.execute(f"ALTER TABLE geo.{table} DISABLE ROW LEVEL SECURITY")
