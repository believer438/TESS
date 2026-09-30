"""Valeurs explicites utilisées uniquement par les doubles Phase 0.

Ces permissions rendent les stubs utilisables pour la démonstration et les
tests, sans transformer une identité de développement en wildcard implicite.
Elles ne doivent pas être utilisées comme profil de production.
"""

from __future__ import annotations

from typing import Final


PHASE0_STUB_PERMISSIONS: Final[list[str]] = [
    "agents:read",
    "chat:write",
    "tools:read",
    "tools:register",
    "missions:read",
    "missions:write",
    "monitoring:read",
    "monitoring:control",
    "iot:read",
    "iot:ingest",
    "core:reason",
    "core:plan",
    "core:audit",
    "location:read",
    "geo:read",
    "traffic:read",
    "mapping:read",
    "commerce:read",
    "commerce:cart",
    "commerce:order",
    "banking:read",
    "payment:read",
    "payment:request",
    "home:read",
    "home:control",
    "device:read",
    "legal:read",
    "government:read",
    "government:report",
    "emergency:*",
    "medical:*",
    "health:read",
    "communication:read",
    "communication:send",
    "communication:call",
    "communication:notify",
    "communication:translate",
]


def phase0_stub_permissions() -> list[str]:
    """Retourne une copie afin qu'un appelant ne modifie pas le catalogue."""

    return list(PHASE0_STUB_PERMISSIONS)


__all__ = ["PHASE0_STUB_PERMISSIONS", "phase0_stub_permissions"]
