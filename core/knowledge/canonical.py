"""Canonical knowledge contracts and persistence helpers.

The canonical record is authoritative structured knowledge. Vector embeddings
are only an index and must carry the record id and version in their lineage.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
import re
from typing import Any

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text

from core.database import db_manager


class KnowledgeVerificationStatus(StrEnum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    DISPUTED = "disputed"
    EXPIRED = "expired"
    SUPERSEDED = "superseded"
    UNKNOWN = "unknown"


class KnowledgeType(StrEnum):
    FACT = "fact"
    HISTORICAL_FACT = "historical_fact"
    CURRENT_STATE = "current_state"
    OBSERVATION = "observation"
    INFERENCE = "inference"
    HYPOTHESIS = "hypothesis"
    DECISION = "decision"
    CAPABILITY = "capability"
    LIMITATION = "limitation"
    CONFLICT = "conflict"
    RULE = "rule"


class KnowledgeStatus(StrEnum):
    ACTIVE = "active"
    PLANNED = "planned"
    DISABLED = "disabled"
    UNAVAILABLE = "unavailable"
    PERMISSION_REQUIRED = "permission_required"
    DEPRECATED = "deprecated"
    SUPERSEDED = "superseded"


class KnowledgeRecord(BaseModel):
    """Versioned fact with provenance, temporal validity and verification."""

    knowledge_id: str = Field(min_length=1, max_length=255)
    subject: str = Field(min_length=1, max_length=255)
    category: str = Field(min_length=1, max_length=64)
    knowledge_type: KnowledgeType
    content: str | None = Field(default=None, max_length=100_000)
    value: dict[str, Any] = Field(default_factory=dict)
    source: str = Field(min_length=1, max_length=1024)
    source_type: str = Field(min_length=1, max_length=64)
    source_priority: int = Field(ge=1, le=100)
    verification_status: KnowledgeVerificationStatus = KnowledgeVerificationStatus.UNKNOWN
    confidence: float = Field(ge=0, le=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    verified_at: datetime | None = None
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    version: int = Field(default=1, ge=1)
    status: KnowledgeStatus = KnowledgeStatus.ACTIVE
    parent_version_id: str | None = None
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    visibility: str = "public"
    tenant_id: str | None = None
    freshness_policy: str = "manual"
    conflict_group: str | None = None
    superseded_by: str | None = None

    @model_validator(mode="after")
    def validate_scope(self) -> "KnowledgeRecord":
        if self.visibility not in {"public", "tenant", "private"}:
            raise ValueError("visibility doit être public, tenant ou private")
        if self.visibility in {"tenant", "private"} and not self.tenant_id:
            raise ValueError("tenant_id requis pour une connaissance privée ou tenant-scoped")
        return self


class CanonicalKnowledgeStore:
    """Persistence for canonical records; embeddings remain a separate index."""

    async def save(self, record: KnowledgeRecord) -> KnowledgeRecord:
        if not db_manager.is_connected:
            raise RuntimeError("PostgreSQL requis pour la connaissance canonique")
        async with db_manager.session() as session:
            await session.execute(
                text(
                    """INSERT INTO core.knowledge_records
                    (knowledge_id, version, parent_version_id, subject, category,
                     knowledge_type, content, value, source, source_type,
                     source_priority, verification_status, confidence, created_at,
                     updated_at, verified_at, valid_from, valid_until, status,
                     visibility, tenant_id, freshness_policy, evidence,
                     conflict_group, superseded_by)
                    VALUES (:knowledge_id, :version, :parent_version_id, :subject,
                     :category, :knowledge_type, :content, CAST(:value AS jsonb),
                     :source, :source_type, :source_priority,
                     :verification_status, :confidence, :created_at, :updated_at,
                     :verified_at, :valid_from, :valid_until, :status, :visibility,
                     :tenant_id, :freshness_policy, CAST(:evidence AS jsonb),
                     :conflict_group, :superseded_by)
                    ON CONFLICT (knowledge_id, version) DO UPDATE SET
                      updated_at = EXCLUDED.updated_at,
                      status = EXCLUDED.status,
                      verification_status = EXCLUDED.verification_status,
                      confidence = EXCLUDED.confidence,
                      valid_until = EXCLUDED.valid_until,
                      evidence = EXCLUDED.evidence,
                      superseded_by = EXCLUDED.superseded_by"""
                ),
                _params(record),
            )
            if record.status == KnowledgeStatus.ACTIVE:
                await session.execute(
                    text(
                        """UPDATE core.knowledge_records
                        SET status = 'superseded',
                            verification_status = 'superseded',
                            superseded_by = :superseded_by,
                            updated_at = :updated_at
                        WHERE knowledge_id = :knowledge_id
                          AND version < :version
                          AND status = 'active'"""
                    ),
                    {
                        "knowledge_id": record.knowledge_id,
                        "version": record.version,
                        "superseded_by": f"{record.knowledge_id}:v{record.version}",
                        "updated_at": record.updated_at,
                    },
                )
                await session.execute(
                    text(
                        """UPDATE core.tess_embeddings
                        SET knowledge_status = 'superseded', updated_at = :updated_at
                        WHERE knowledge_id = :knowledge_id
                          AND knowledge_version < :version
                          AND knowledge_status = 'active'"""
                    ),
                    {
                        "knowledge_id": record.knowledge_id,
                        "version": record.version,
                        "updated_at": record.updated_at,
                    },
                )
        return record

    async def get_current(
        self, knowledge_id: str, *, now: datetime | None = None
    ) -> KnowledgeRecord | None:
        if not db_manager.is_connected:
            raise RuntimeError("PostgreSQL requis pour la connaissance canonique")
        now = now or datetime.now(UTC)
        async with db_manager.session() as session:
            row = (
                await session.execute(
                    text(
                        """SELECT * FROM core.knowledge_records
                        WHERE knowledge_id = :knowledge_id
                          AND status = 'active'
                          AND verification_status NOT IN ('expired', 'superseded')
                          AND (valid_from IS NULL OR valid_from <= :now)
                          AND (valid_until IS NULL OR valid_until > :now)
                        ORDER BY source_priority ASC, version DESC
                        LIMIT 1"""
                    ),
                    {"knowledge_id": knowledge_id, "now": now},
                )
            ).mappings().first()
        return KnowledgeRecord.model_validate(dict(row)) if row else None

    async def list_versions(self, knowledge_id: str) -> list[KnowledgeRecord]:
        if not db_manager.is_connected:
            raise RuntimeError("PostgreSQL requis pour la connaissance canonique")
        async with db_manager.session() as session:
            rows = (
                await session.execute(
                    text(
                        """SELECT * FROM core.knowledge_records
                        WHERE knowledge_id = :knowledge_id
                        ORDER BY version DESC"""
                    ),
                    {"knowledge_id": knowledge_id},
                )
            ).mappings().all()
        return [KnowledgeRecord.model_validate(dict(row)) for row in rows]

    async def current_for_ids(
        self,
        knowledge_ids: set[str],
        *,
        now: datetime | None = None,
    ) -> dict[str, KnowledgeRecord]:
        """Resolve the authoritative current version for indexed records."""
        if not db_manager.is_connected or not knowledge_ids:
            return {}
        now = now or datetime.now(UTC)
        names = {
            f"knowledge_id_{index}": value
            for index, value in enumerate(sorted(knowledge_ids))
        }
        placeholders = ", ".join(f":{name}" for name in names)
        params: dict[str, Any] = {**names, "now": now}
        async with db_manager.session() as session:
            rows = (
                await session.execute(
                    text(
                        f"""SELECT DISTINCT ON (knowledge_id) *
                        FROM core.knowledge_records
                        WHERE knowledge_id IN ({placeholders})
                          AND status = 'active'
                          AND verification_status NOT IN ('expired', 'superseded')
                          AND (valid_from IS NULL OR valid_from <= :now)
                          AND (valid_until IS NULL OR valid_until > :now)
                        ORDER BY knowledge_id, source_priority ASC, version DESC,
                                 updated_at DESC"""
                    ),
                    params,
                )
            ).mappings().all()
        return {
            str(row["knowledge_id"]): KnowledgeRecord.model_validate(dict(row))
            for row in rows
        }

    async def list_current_by_categories(
        self, categories: set[str], *, limit: int = 10
    ) -> list[KnowledgeRecord]:
        """Return current verified public records for a semantic source scope."""
        if not db_manager.is_connected or not categories:
            return []
        safe_limit = max(1, min(int(limit), 50))
        values = {
            f"category_{index}": value
            for index, value in enumerate(sorted(categories))
        }
        placeholders = ", ".join(f":{name}" for name in values)
        async with db_manager.session() as session:
            rows = (
                await session.execute(
                    text(
                        f"""SELECT DISTINCT ON (knowledge_id) *
                        FROM core.knowledge_records
                        WHERE category IN ({placeholders})
                          AND visibility = 'public'
                          AND status = 'active'
                          AND verification_status = 'verified'
                        ORDER BY knowledge_id, source_priority ASC, version DESC,
                                 updated_at DESC
                        LIMIT :limit"""
                    ),
                    {**values, "limit": safe_limit},
                )
            ).mappings().all()
        return [KnowledgeRecord.model_validate(dict(row)) for row in rows]

    async def search_current(
        self, query: str, *, limit: int = 10
    ) -> list[KnowledgeRecord]:
        """Bounded lexical fallback over verified canonical facts.

        This is a source-level fallback when the semantic router did not
        provide a scope; it never searches conversation memory or unverified
        records and remains complementary to pgvector retrieval.
        """
        if not db_manager.is_connected:
            return []
        tokens = list(dict.fromkeys(
            token for token in re.findall(r"[\wÀ-ÿ]{4,}", query.casefold())
            if token not in {"quelle", "quels", "quelles", "avec", "dans", "pour"}
        ))[:8]
        if not tokens:
            return []
        clauses = []
        candidate_limit = max(50, min(int(limit) * 10, 200))
        params: dict[str, Any] = {"limit": candidate_limit}
        for index, token in enumerate(tokens):
            key = f"token_{index}"
            clauses.append(f"(content ILIKE :{key} OR subject ILIKE :{key})")
            params[key] = f"%{token}%"
        async with db_manager.session() as session:
            rows = (
                await session.execute(
                    text(
                        f"""SELECT DISTINCT ON (knowledge_id) *
                        FROM core.knowledge_records
                        WHERE status = 'active'
                          AND verification_status = 'verified'
                          AND visibility = 'public'
                          AND ({' OR '.join(clauses)})
                        ORDER BY knowledge_id, version DESC, updated_at DESC
                        LIMIT :limit"""
                    ),
                    params,
                )
            ).mappings().all()
        records = [KnowledgeRecord.model_validate(dict(row)) for row in rows]
        def relevance(record: KnowledgeRecord) -> tuple[int, int, int]:
            haystack = f"{record.subject} {record.content or ''}".casefold()
            matches = sum(token in haystack for token in tokens)
            return (-matches, record.source_priority, -record.version)
        return sorted(records, key=relevance)[: max(1, min(int(limit), 50))]


def _params(record: KnowledgeRecord) -> dict[str, Any]:
    # Keep datetime instances for asyncpg's timestamptz encoder. Only JSONB
    # values need explicit serialization for the text CASTs in the SQL query.
    data = record.model_dump(mode="python")
    import json

    data["knowledge_type"] = record.knowledge_type.value
    data["verification_status"] = record.verification_status.value
    data["status"] = record.status.value
    data["value"] = json.dumps(record.value, ensure_ascii=False)
    data["evidence"] = json.dumps(record.evidence, ensure_ascii=False)
    return data


__all__ = [
    "CanonicalKnowledgeStore",
    "KnowledgeRecord",
    "KnowledgeStatus",
    "KnowledgeType",
    "KnowledgeVerificationStatus",
]
