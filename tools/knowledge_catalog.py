"""Validate and inspect the versioned TESS knowledge catalogue.

This command is deliberately read-only. It validates that catalogue entries
point to tracked, non-secret source files before a separate ingestion job is
allowed to write embeddings to the configured vector store.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml


ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "data" / "knowledge" / "catalog.yaml"
ALLOWED_CATEGORIES = {
    "governance",
    "architecture",
    "api",
    "agents",
    "workflows",
    "operations",
    "domain",
}
FORBIDDEN_PARTS = {
    ".env",
    ".env.production",
    "secrets",
    "data/runtime",
}


def load_catalog() -> dict[str, Any]:
    with CATALOG_PATH.open("r", encoding="utf-8") as handle:
        catalog = yaml.safe_load(handle)
    if not isinstance(catalog, dict):
        raise ValueError("Le catalogue doit être un objet YAML")
    return catalog


def validate_catalog(catalog: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(catalog.get("catalog_version"), str):
        errors.append("catalog_version manquant ou invalide")
    documents = catalog.get("documents")
    if not isinstance(documents, list) or not documents:
        return errors + ["documents doit être une liste non vide"]

    identifiers: set[str] = set()
    for index, document in enumerate(documents):
        prefix = f"documents[{index}]"
        if not isinstance(document, dict):
            errors.append(f"{prefix} doit être un objet")
            continue
        for field in ("id", "version", "category", "source_type", "path", "citation"):
            if not isinstance(document.get(field), str) or not document[field].strip():
                errors.append(f"{prefix}.{field} manquant")
        identifier = document.get("id")
        if identifier in identifiers:
            errors.append(f"Identifiant dupliqué: {identifier}")
        identifiers.add(identifier)
        if document.get("category") not in ALLOWED_CATEGORIES:
            errors.append(f"{prefix}.category invalide: {document.get('category')}")
        relative_path = Path(str(document.get("path", "")))
        if relative_path.is_absolute() or ".." in relative_path.parts:
            errors.append(f"{prefix}.path doit rester dans le dépôt")
            continue
        normalized = str(relative_path).replace("\\", "/")
        if any(part in normalized for part in FORBIDDEN_PARTS):
            errors.append(f"{prefix}.path pointe vers une zone interdite")
        if not (ROOT / relative_path).is_file():
            errors.append(f"{prefix}.path introuvable: {relative_path}")
        if document.get("visibility") not in {"public", "tenant", "private"}:
            errors.append(f"{prefix}.visibility invalide")
        if document.get("status") not in {"active", "deprecated"}:
            errors.append(f"{prefix}.status invalide")
    return errors


def command_validate() -> int:
    try:
        catalog = load_catalog()
        errors = validate_catalog(catalog)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"OK: {len(catalog['documents'])} sources valides")
    return 0


def command_list() -> int:
    catalog = load_catalog()
    errors = validate_catalog(catalog)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(json.dumps(catalog["documents"], ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("validate", "list"))
    args = parser.parse_args()
    return command_validate() if args.command == "validate" else command_list()


if __name__ == "__main__":
    raise SystemExit(main())
