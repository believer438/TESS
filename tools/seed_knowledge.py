"""Inject the versioned TESS knowledge pack into PostgreSQL and pgvector.

The command is explicit by design: it never runs during API startup. It loads
only the reviewed records in ``data/knowledge/records.yaml`` and writes the
canonical row before indexing the same version in pgvector.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import psycopg
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config.settings import VectorBackend
from core.intelligence.config import get_ai_settings
from core.database.config import DatabaseSettings
from core.intelligence.factory import create_embedding_provider
from core.knowledge.canonical import KnowledgeRecord
from core.memory.vector_store import _vector_literal


RECORDS_PATH = ROOT / "data" / "knowledge" / "records.yaml"
CATALOG_PATH = ROOT / "data" / "knowledge" / "catalog.yaml"


def load_records() -> list[KnowledgeRecord]:
    with RECORDS_PATH.open("r", encoding="utf-8") as handle:
        payload: Any = yaml.safe_load(handle)
    if not isinstance(payload, dict) or not isinstance(payload.get("records"), list):
        raise ValueError("records.yaml doit contenir une liste records")
    return [KnowledgeRecord.model_validate(record) for record in payload["records"]]


def load_catalog_records() -> list[KnowledgeRecord]:
    with CATALOG_PATH.open("r", encoding="utf-8") as handle:
        catalog: Any = yaml.safe_load(handle)
    records: list[KnowledgeRecord] = []
    for document in catalog.get("documents", []):
        source_path = ROOT / document["path"]
        content = source_path.read_text(encoding="utf-8")
        # Keep chunks bounded for embedding providers while preserving enough
        # context for a useful citation. The overlap avoids cutting a fact at
        # an arbitrary boundary without creating a second canonical version.
        chunk_size = 6000
        overlap = 400
        start = 0
        chunk_index = 0
        while start < len(content):
            chunk = content[start : start + chunk_size].strip()
            if chunk:
                records.append(
                    KnowledgeRecord(
                        knowledge_id=f"source.{document['id']}.chunk.{chunk_index:04d}",
                        subject=f"source:{document['id']}",
                        category=document["category"],
                        knowledge_type="fact",
                        content=chunk,
                        value={
                            "document_id": document["id"],
                            "document_version": document["version"],
                            "chunk_index": chunk_index,
                        },
                        source=document["path"],
                        source_type=document["source_type"],
                        source_priority=3,
                        verification_status="verified",
                        confidence=0.95,
                        version=1,
                        status="active",
                        visibility=document["visibility"],
                        freshness_policy="release",
                        evidence=[
                            {
                                "type": "repository_document",
                                "path": document["path"],
                                "catalog_version": "1.0.0",
                            }
                        ],
                    )
                )
            start += chunk_size - overlap
            chunk_index += 1
    return records


def _save_canonical(conn: psycopg.Connection, record: KnowledgeRecord) -> None:
    params = record.model_dump(mode="python")
    params.update(
        {
            "knowledge_type": record.knowledge_type.value,
            "verification_status": record.verification_status.value,
            "status": record.status.value,
            "value": json.dumps(record.value, ensure_ascii=False),
            "evidence": json.dumps(record.evidence, ensure_ascii=False),
        }
    )
    conn.execute(
        """INSERT INTO core.knowledge_records
        (knowledge_id, version, parent_version_id, subject, category,
         knowledge_type, content, value, source, source_type, source_priority,
         verification_status, confidence, created_at, updated_at, verified_at,
         valid_from, valid_until, status, visibility, tenant_id,
         freshness_policy, evidence, conflict_group, superseded_by)
        VALUES (%(knowledge_id)s, %(version)s, %(parent_version_id)s,
         %(subject)s, %(category)s, %(knowledge_type)s, %(content)s,
         %(value)s::jsonb, %(source)s, %(source_type)s, %(source_priority)s,
         %(verification_status)s, %(confidence)s, %(created_at)s,
         %(updated_at)s, %(verified_at)s, %(valid_from)s, %(valid_until)s,
         %(status)s, %(visibility)s, %(tenant_id)s, %(freshness_policy)s,
         %(evidence)s::jsonb, %(conflict_group)s, %(superseded_by)s)
        ON CONFLICT (knowledge_id, version) DO UPDATE SET
          updated_at = EXCLUDED.updated_at,
          status = EXCLUDED.status,
          verification_status = EXCLUDED.verification_status,
          confidence = EXCLUDED.confidence,
          valid_until = EXCLUDED.valid_until,
          evidence = EXCLUDED.evidence,
          superseded_by = EXCLUDED.superseded_by""",
        params,
    )
    if record.status.value == "active":
        conn.execute(
            """UPDATE core.knowledge_records
            SET status = 'superseded', verification_status = 'superseded',
                superseded_by = %(superseded_by)s, updated_at = %(updated_at)s
            WHERE knowledge_id = %(knowledge_id)s AND version < %(version)s
              AND status = 'active'""",
            {
                "knowledge_id": record.knowledge_id,
                "version": record.version,
                "superseded_by": f"{record.knowledge_id}:v{record.version}",
                "updated_at": record.updated_at,
            },
        )
        conn.execute(
            """UPDATE core.tess_embeddings
            SET knowledge_status = 'superseded', updated_at = %(updated_at)s
            WHERE knowledge_id = %(knowledge_id)s
              AND knowledge_version < %(version)s
              AND knowledge_status = 'active'""",
            {
                "knowledge_id": record.knowledge_id,
                "version": record.version,
                "updated_at": record.updated_at,
            },
        )


async def seed(*, dry_run: bool, include_catalog: bool) -> int:
    records = load_records()
    if include_catalog:
        records.extend(load_catalog_records())
    settings = get_ai_settings()
    if settings.vector_backend != VectorBackend.PGVECTOR and not dry_run:
        raise RuntimeError(
            "Refus d'injecter sans pgvector: configurez TESS_VECTOR_BACKEND=pgvector"
        )
    print(f"records={len(records)} vector_backend={settings.vector_backend.value}")
    if dry_run:
        for record in records:
            print(f"DRY-RUN {record.knowledge_id}:v{record.version} status={record.status.value}")
        return len(records)

    database_url = DatabaseSettings().sync_url.replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    embedder = create_embedding_provider()
    # Supabase poolers may route consecutive transactions to different
    # backend sessions. Disable psycopg prepared statements so a server-side
    # prepared name cannot collide across those sessions.
    with psycopg.connect(
        database_url,
        connect_timeout=30,
        prepare_threshold=None,
    ) as conn:
        for record in records:
            content = record.content or str(record.value)
            embedding = (await embedder.embed(content)).vector
            if len(embedding) != settings.vector_dimension:
                raise RuntimeError(
                    f"Dimension embedding invalide pour {record.knowledge_id}"
                )
            namespace = (
                f"tenant:{record.tenant_id}"
                if record.visibility in {"tenant", "private"} and record.tenant_id
                else "knowledge:public"
            )
            metadata = {
                "source_id": record.knowledge_id,
                "knowledge_id": record.knowledge_id,
                "knowledge_version": record.version,
                "knowledge_status": record.status.value,
                "visibility": record.visibility,
                "subject": record.subject,
                "category": record.category,
                "source": record.source,
                "source_type": record.source_type,
                "source_priority": record.source_priority,
                "verification_status": record.verification_status.value,
                "confidence": record.confidence,
                "citation": record.source,
                "evidence": record.evidence,
            }
            with conn.transaction():
                _save_canonical(conn, record)
                conn.execute(
                    """INSERT INTO core.tess_embeddings
                    (id, namespace, content, embedding, metadata, knowledge_id,
                     knowledge_version, knowledge_status)
                    VALUES (%(id)s, %(namespace)s, %(content)s,
                     %(embedding)s::vector, %(metadata)s::jsonb,
                     %(knowledge_id)s, %(knowledge_version)s, %(knowledge_status)s)
                    ON CONFLICT (id) DO UPDATE SET
                      namespace = EXCLUDED.namespace, content = EXCLUDED.content,
                      embedding = EXCLUDED.embedding, metadata = EXCLUDED.metadata,
                      knowledge_id = EXCLUDED.knowledge_id,
                      knowledge_version = EXCLUDED.knowledge_version,
                      knowledge_status = EXCLUDED.knowledge_status,
                      updated_at = now()""",
                    {
                        "id": f"knowledge:{record.knowledge_id}:v{record.version}",
                        "namespace": namespace,
                        "content": content,
                        "embedding": _vector_literal(embedding),
                        "metadata": json.dumps(metadata, ensure_ascii=False),
                        "knowledge_id": record.knowledge_id,
                        "knowledge_version": record.version,
                        "knowledge_status": record.status.value,
                    },
                )
            print(f"INDEXED {record.knowledge_id}:v{record.version}", flush=True)
    return len(records)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="valide les enregistrements sans connexion ni écriture",
    )
    parser.add_argument(
        "--include-catalog",
        action="store_true",
        help="ajoute les sources documentaires cataloguées, découpées en chunks",
    )
    args = parser.parse_args()
    asyncio.run(seed(dry_run=args.dry_run, include_catalog=args.include_catalog))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
