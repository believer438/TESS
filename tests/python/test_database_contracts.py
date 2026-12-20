from pathlib import Path

from core.database.base import Base


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "migrations" / "versions" / "004_runtime_platform.py"
FOLLOWUP_IDEMPOTENCY_MIGRATION = (
    ROOT / "migrations" / "versions" / "021_followup_idempotency.py"
)


def test_runtime_models_register_all_durable_responsibilities():
    expected = {
        "core.agent_records",
        "core.tool_records",
        "core.workflow_records",
        "core.model_provider_configs",
        "core.memory_partitions",
        "core.memory_records",
        "core.task_runs",
        "core.outbox_events",
        "core.dead_letter_jobs",
        "core.webhook_deliveries",
        "core.data_lineage",
        "core.feature_flags",
    }
    assert expected.issubset(Base.metadata.tables)


def test_runtime_migration_has_rls_and_backend_only_grants():
    source = MIGRATION.read_text(encoding="utf-8")
    assert "ENABLE ROW LEVEL SECURITY" in source
    assert "REVOKE ALL ON TABLE core." in source
    assert "WITH CHECK (tenant_id = tess.current_tenant_id())" in source
    assert "audit_append_only_service" in source
    assert "DROP TABLE IF EXISTS core.task_runs" not in source
    assert "DROP TABLE IF EXISTS core.memory_records" not in source


def test_jwt_claim_helpers_fail_closed_for_malformed_uuid_values():
    source = MIGRATION.read_text(encoding="utf-8")
    assert "THEN current_setting('request.jwt.claim.sub', true)::uuid ELSE NULL END" in source
    assert "NULLIF(current_setting('request.jwt.claim.tenant_id', true), '')" in source
    assert "NULLIF(current_setting('request.jwt.claim.oid', true), '')" in source
    assert "THEN claim::uuid ELSE NULL END" in source


def test_followup_idempotency_migration_has_a_user_scoped_unique_index():
    source = FOLLOWUP_IDEMPOTENCY_MIGRATION.read_text(encoding="utf-8")
    assert 'revision = "021_followup_idempotency"' in source
    assert 'down_revision = "020_incident_operations_indexes"' in source
    assert "ON core.follow_ups(user_id, idempotency_key)" in source
    assert "WHERE idempotency_key IS NOT NULL" in source
