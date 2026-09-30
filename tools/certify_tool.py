"""Certification locale d'un Tool Manifest avant publication."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "packages" / "contracts" / "python"
if str(CONTRACTS) not in sys.path:
    sys.path.insert(0, str(CONTRACTS))

from tess_contracts.models import RiskLevel, ToolManifest  # noqa: E402


def certify_document(document: Any) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(document, dict):
        return {"valid": False, "errors": ["Le manifeste doit être un objet"], "warnings": [], "checks": []}
    checks = ["shape", "required_fields", "risk_controls", "secret_free"]
    try:
        manifest = ToolManifest.model_validate(document)
    except Exception as exc:
        return {"valid": False, "errors": [str(exc)], "warnings": [], "checks": checks}
    if manifest.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL} and not manifest.authentication_required:
        errors.append("Un tool HIGH/CRITICAL doit exiger l'authentification")
    if manifest.risk_level == RiskLevel.CRITICAL and not manifest.confirmation_required:
        warnings.append("Un tool CRITICAL sans confirmation explicite exige une policy documentée")
    if manifest.status == "ENABLED" and manifest.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}:
        warnings.append("Activation production à soumettre à une revue humaine et un staging")
    return {
        "valid": not errors, "tool_id": manifest.tool_id, "version": manifest.version,
        "risk_level": manifest.risk_level.value, "checks": checks,
        "errors": errors, "warnings": warnings,
    }


def load_document(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle) if path.suffix.lower() == ".json" else yaml.safe_load(handle)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Certifie un Tool Manifest TESS")
    parser.add_argument("path", type=Path)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = certify_document(load_document(args.path))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        report = {"valid": False, "errors": [str(exc)], "warnings": [], "checks": ["load"]}
    print(json.dumps(report, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0 if report["valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
