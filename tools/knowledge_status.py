"""Print non-sensitive integrity counts for the canonical knowledge system."""

from __future__ import annotations

import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.database.config import DatabaseSettings  # noqa: E402


def main() -> int:
    url = DatabaseSettings().sync_url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(url, connect_timeout=30) as conn:
        with conn.cursor() as cursor:
            checks = {
                "CANONICAL_ROWS": "SELECT count(*) FROM core.knowledge_records",
                "VECTOR_ROWS": "SELECT count(*) FROM core.tess_embeddings WHERE knowledge_id IS NOT NULL",
                "ACTIVE_ROWS": "SELECT count(*) FROM core.knowledge_records WHERE status = 'active'",
                "ACTIVE_VECTOR_ROWS": "SELECT count(*) FROM core.tess_embeddings WHERE knowledge_status = 'active' AND knowledge_id IS NOT NULL",
                "BROKEN_LINEAGE": "SELECT count(*) FROM core.tess_embeddings WHERE knowledge_id IS NOT NULL AND (knowledge_version IS NULL OR metadata->>'knowledge_id' IS NULL)",
            }
            for label, query in checks.items():
                cursor.execute(query)
                print(f"{label}={cursor.fetchone()[0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
