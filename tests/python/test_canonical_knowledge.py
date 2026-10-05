from __future__ import annotations

import pytest

from core.knowledge.canonical import (
    KnowledgeRecord,
    KnowledgeStatus,
    KnowledgeType,
    KnowledgeVerificationStatus,
)


def _record(**overrides) -> KnowledgeRecord:
    values = {
        "knowledge_id": "tess.test.fact",
        "subject": "T.E.S.S.",
        "category": "test",
        "knowledge_type": KnowledgeType.FACT,
        "content": "Fait vérifié de test",
        "source": "tests/python/test_canonical_knowledge.py",
        "source_type": "test",
        "source_priority": 2,
        "verification_status": KnowledgeVerificationStatus.VERIFIED,
        "confidence": 1.0,
    }
    values.update(overrides)
    return KnowledgeRecord.model_validate(values)


def test_canonical_record_has_required_lineage_and_temporal_fields() -> None:
    record = _record()

    assert record.version == 1
    assert record.status is KnowledgeStatus.ACTIVE
    assert record.created_at is not None
    assert record.updated_at is not None
    assert record.evidence == []


def test_tenant_knowledge_requires_a_tenant_id() -> None:
    with pytest.raises(ValueError, match="tenant_id requis"):
        _record(visibility="tenant")


def test_planned_capability_is_not_verified_as_current() -> None:
    record = _record(
        knowledge_id="tess.test.planned",
        knowledge_type=KnowledgeType.CAPABILITY,
        status=KnowledgeStatus.PLANNED,
    )

    assert record.status is KnowledgeStatus.PLANNED
    assert record.status is not KnowledgeStatus.ACTIVE
