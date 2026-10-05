"""Persist verified relationships in the territorial world model."""

from alembic import op


revision = "018_geo_place_relations"
down_revision = "017_geo_world_model_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS geo.place_relations (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        source_place_id uuid NOT NULL REFERENCES geo.places(id) ON DELETE CASCADE,
        target_place_id uuid NOT NULL REFERENCES geo.places(id) ON DELETE CASCADE,
        relation varchar(64) NOT NULL,
        metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT place_relations_no_self CHECK (source_place_id <> target_place_id),
        CONSTRAINT place_relations_unique UNIQUE (source_place_id, target_place_id, relation)
        )"""
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS place_relations_source_idx "
        "ON geo.place_relations(source_place_id, relation)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS place_relations_target_idx "
        "ON geo.place_relations(target_place_id, relation)"
    )
    op.execute("ALTER TABLE geo.place_relations ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE geo.place_relations FROM anon, authenticated")
    op.execute("DROP POLICY IF EXISTS place_relations_backend_only ON geo.place_relations")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS geo.place_relations")
