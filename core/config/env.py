"""Chemins des fichiers .env modulaires TESS."""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

ENV_MODULE_NAMES: tuple[str, ...] = (
    ".env",
    ".env.identity",
    ".env.database",
    ".env.ai",
    ".env.connectors",
    ".env.security",
)


def env_module_paths() -> tuple[str, ...]:
    """Retourne les chemins absolus de tous les modules .env (fichiers absents ignorés par pydantic-settings)."""
    return tuple(str(PROJECT_ROOT / name) for name in ENV_MODULE_NAMES)
