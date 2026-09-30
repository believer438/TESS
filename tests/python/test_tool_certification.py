from tools.certify_tool import certify_document


def valid_manifest(**overrides):
    result = {
        "tool_id": "demo-lookup", "name": "Demo Lookup", "version": "1.0.0",
        "description": "Lecture locale", "input_schema_ref": "contracts://demo/input/v1",
        "output_schema_ref": "contracts://demo/output/v1", "permissions": ["demo:read"],
        "risk_level": "LOW", "side_effects": False, "confirmation_required": False,
        "authentication_required": True, "timeout_ms": 3000, "rate_limit_per_minute": 30,
        "status": "DISABLED",
    }
    result.update(overrides)
    return result


def test_tool_manifest_certification_accepts_safe_contract() -> None:
    report = certify_document(valid_manifest())
    assert report["valid"] is True
    assert report["tool_id"] == "demo-lookup"


def test_tool_manifest_certification_rejects_critical_without_authentication() -> None:
    report = certify_document(valid_manifest(risk_level="CRITICAL", authentication_required=False))
    assert report["valid"] is False
    assert any("authentification" in error for error in report["errors"])


def test_tool_manifest_certification_warns_on_critical_without_confirmation() -> None:
    report = certify_document(valid_manifest(risk_level="CRITICAL", confirmation_required=False))
    assert report["valid"] is True
    assert report["warnings"]
