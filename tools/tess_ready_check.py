#!/usr/bin/env python3
"""
Validation automatique TESS Ready — structure, imports, agent count.

Usage (depuis T.E.S.S/) :
    PYTHONPATH=. python tools/tess_ready_check.py
"""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_PATHS = [
    "bootstrap.py",
    "main.py",
    "core/api/app.py",
    "core/orchestrator/orchestrator.py",
    "core/mission/system.py",
    "core/audit/logger.py",
    "core/policy/engine.py",
    "agents/tess_bootstrap.py",
    "agents/bootstrap.py",
    "tests/integration/test_tess_pipeline.py",
]

REQUIRED_IMPORTS = [
    "bootstrap",
    "main",
    "core.api.app",
    "agents.tess_bootstrap",
    "core.orchestrator.orchestrator",
    "core.mission.persistence",
    "core.api.middleware.rate_limit",
]


def check_llm_configuration() -> tuple[str, str]:
    """Report configuration without making a provider call or exposing secrets."""
    from core.intelligence.config import AIProviderName, get_ai_settings

    settings = get_ai_settings()
    provider = settings.effective_provider()
    if provider == AIProviderName.HEURISTIC:
        return "DEGRADED", "mode heuristique sélectionné; aucun modèle LLM configuré"
    if not settings.has_llm_credentials():
        return "UNAVAILABLE", f"provider {provider.value} sélectionné, identifiants absents"
    return (
        "CONFIGURED_NOT_PROBED",
        f"provider {provider.value} configuré; connectivité à vérifier avec tools/check_llm.py --call",
    )


def check_bid_configuration(identity_settings=None) -> tuple[str, str]:
    """Report B-ID client readiness without contacting the issuer or printing secrets."""
    from core.config.settings import IdentitySettings
    from core.identity.oidc import BIDTokenIntrospector

    settings = identity_settings or IdentitySettings()
    try:
        introspector = BIDTokenIntrospector.from_settings(settings)
    except ValueError:
        return "INVALID", "configuration OIDC partielle; compléter issuer, endpoint, audience et client privé"
    if introspector is None:
        return "DISABLED", "client confidentiel absent; validation B-ID désactivée"
    return (
        "CONFIGURED_NOT_PROBED",
        "client confidentiel configuré; introspection réelle à vérifier avec un token de test",
    )


def check_structure() -> list[str]:
    errors: list[str] = []
    for rel in REQUIRED_PATHS:
        if not (ROOT / rel).exists():
            errors.append(f"Fichier manquant : {rel}")
    return errors


def check_imports() -> list[str]:
    errors: list[str] = []
    sys.path.insert(0, str(ROOT))
    for module in REQUIRED_IMPORTS:
        try:
            importlib.import_module(module)
        except Exception as exc:
            errors.append(f"Import échoué {module}: {exc}")
    return errors


async def check_bootstrap() -> list[str]:
    errors: list[str] = []
    sys.path.insert(0, str(ROOT))
    from bootstrap import EXPECTED_AGENT_COUNT, bootstrap_platform

    platform = await bootstrap_platform(connect_db=False)
    count = platform.agent_count()
    if count != EXPECTED_AGENT_COUNT:
        errors.append(f"Registre métier non canonique: {count} (attendu exactement {EXPECTED_AGENT_COUNT})")
    if platform.tess.tool_count() < 10:
        errors.append(f"Tools insuffisants: {platform.tess.tool_count()}")
    if platform.core_orchestrator is None:
        errors.append("Orchestrateur non initialisé")
    if platform.audit_logger is None:
        errors.append("Audit logger non initialisé")
    if platform.policy_engine is None:
        errors.append("Policy engine non initialisé")
    return errors


def check_security_defaults() -> list[str]:
    errors: list[str] = []
    sys.path.insert(0, str(ROOT))
    from core.config.settings import ApiSettings

    defaults = ApiSettings()
    if defaults.auth_dev_bypass:
        errors.append("auth_dev_bypass doit être False par défaut")
    if not defaults.rate_limit_enabled:
        errors.append("rate_limit_enabled doit être True par défaut")
    return errors


async def main() -> int:
    print("TESS Ready Check")
    print("=" * 40)

    all_errors: list[str] = []
    for name, fn in (
        ("Structure", lambda: check_structure()),
        ("Imports", lambda: check_imports()),
        ("Sécurité Phase 1", lambda: check_security_defaults()),
    ):
        errs = fn()
        status = "OK" if not errs else "FAIL"
        print(f"[{status}] {name}")
        for e in errs:
            print(f"  - {e}")
        all_errors.extend(errs)

    bootstrap_errors = await check_bootstrap()
    status = "OK" if not bootstrap_errors else "FAIL"
    print(f"[{status}] Bootstrap")
    for e in bootstrap_errors:
        print(f"  - {e}")
    all_errors.extend(bootstrap_errors)

    llm_status, llm_detail = check_llm_configuration()
    print(f"[{llm_status}] Modèle LLM — {llm_detail}")
    from core.config import get_settings

    bid_status, bid_detail = check_bid_configuration(get_settings().identity)
    print(f"[{bid_status}] B-ID — {bid_detail}")

    print("=" * 40)
    if all_errors:
        print(f"ÉCHEC — {len(all_errors)} problème(s)")
        return 1
    if llm_status == "UNAVAILABLE":
        print("SOCLE PRÊT — exécution cognitive indisponible tant que le modèle n'est pas configuré")
    elif llm_status == "DEGRADED":
        print("SOCLE PRÊT — mode heuristique, sans modèle LLM")
    else:
        print("SOCLE PRÊT — modèle configuré, appel réel non vérifié")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
