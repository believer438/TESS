"""Canonical, versioned knowledge records and vector lineage."""

from alembic import op


revision = "019_canonical_knowledge"
down_revision = "018_geo_place_relations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE IF NOT EXISTS core.knowledge_records (
        knowledge_id VARCHAR(255) NOT NULL,
        version INTEGER NOT NULL,
        parent_version_id VARCHAR(255),
        subject VARCHAR(255) NOT NULL,
        category VARCHAR(64) NOT NULL,
        knowledge_type VARCHAR(64) NOT NULL,
        content TEXT,
        value JSONB NOT NULL DEFAULT '{}'::jsonb,
        source VARCHAR(1024) NOT NULL,
        source_type VARCHAR(64) NOT NULL,
        source_priority INTEGER NOT NULL,
        verification_status VARCHAR(32) NOT NULL,
        confidence DOUBLE PRECISION NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        verified_at TIMESTAMPTZ,
        valid_from TIMESTAMPTZ,
        valid_until TIMESTAMPTZ,
        status VARCHAR(32) NOT NULL,
        visibility VARCHAR(32) NOT NULL DEFAULT 'public',
        tenant_id VARCHAR(255),
        freshness_policy VARCHAR(64) NOT NULL DEFAULT 'manual',
        evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
        conflict_group VARCHAR(255),
        superseded_by VARCHAR(255),
        PRIMARY KEY (knowledge_id, version),
        CONSTRAINT knowledge_confidence_range
          CHECK (confidence >= 0 AND confidence <= 1),
        CONSTRAINT knowledge_version_positive CHECK (version > 0),
        CONSTRAINT knowledge_visibility_scope CHECK (
          (visibility IN ('tenant', 'private') AND tenant_id IS NOT NULL)
          OR visibility = 'public'
        )
    )"""
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS knowledge_subject_idx "
        "ON core.knowledge_records(subject, category)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS knowledge_current_idx "
        "ON core.knowledge_records(knowledge_id, status, valid_from, valid_until)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS knowledge_verification_idx "
        "ON core.knowledge_records(verification_status, source_priority)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS knowledge_conflict_idx "
        "ON core.knowledge_records(conflict_group)"
    )
    op.execute("ALTER TABLE core.knowledge_records ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE core.knowledge_records FROM anon, authenticated")

    op.execute(
        """ALTER TABLE core.tess_embeddings
        ADD COLUMN IF NOT EXISTS knowledge_id VARCHAR(255),
        ADD COLUMN IF NOT EXISTS knowledge_version INTEGER,
        ADD COLUMN IF NOT EXISTS knowledge_status VARCHAR(32) NOT NULL DEFAULT 'active'"""
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS tess_embeddings_knowledge_idx "
        "ON core.tess_embeddings(knowledge_id, knowledge_version, knowledge_status)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS core.tess_embeddings_knowledge_idx")
    op.execute(
        "ALTER TABLE core.tess_embeddings "
        "DROP COLUMN IF EXISTS knowledge_id, "
        "DROP COLUMN IF EXISTS knowledge_version, "
        "DROP COLUMN IF EXISTS knowledge_status"
    )
    op.execute("DROP TABLE IF EXISTS core.knowledge_records")
