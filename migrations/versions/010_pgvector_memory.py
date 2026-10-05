"""Store RAG embeddings durably in Supabase pgvector."""

from alembic import op


revision = "010_pgvector_memory"
down_revision = "009_followups_prefs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Supabase exposes pgvector under the ``vector`` extension.  The backend
    # keeps the JSONB embedding on memory_records for backwards compatibility;
    # this dedicated table is the indexed retrieval path.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        """CREATE TABLE IF NOT EXISTS core.tess_embeddings (
        id VARCHAR(255) PRIMARY KEY,
        namespace VARCHAR(255) NOT NULL,
        content TEXT NOT NULL,
        embedding vector(1536) NOT NULL,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )"""
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS tess_embeddings_namespace_idx "
        "ON core.tess_embeddings(namespace)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS tess_embeddings_embedding_hnsw_idx "
        "ON core.tess_embeddings USING hnsw (embedding vector_cosine_ops)"
    )

    # The table is private to the backend.  If it is ever exposed through a
    # Supabase API role, the namespace policy still prevents cross-tenant reads.
    op.execute("ALTER TABLE core.tess_embeddings ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE core.tess_embeddings FROM anon, authenticated")
    op.execute("DROP POLICY IF EXISTS tess_embeddings_tenant_isolation ON core.tess_embeddings")
    op.execute(
        """CREATE POLICY tess_embeddings_tenant_isolation
        ON core.tess_embeddings FOR ALL TO authenticated
        USING (
          split_part(namespace, ':', 1) = 'tenant'
          AND split_part(namespace, ':', 2) = tess.current_tenant_id()::text
        )
        WITH CHECK (
          split_part(namespace, ':', 1) = 'tenant'
          AND split_part(namespace, ':', 2) = tess.current_tenant_id()::text
        )"""
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS core.tess_embeddings")
