"""Garde-fous déterministes aux frontières non fiables de TESS."""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlparse

_INJECTION_PATTERNS = (
    r"ignore\s+(?:toutes?\s+)?(?:tes|les|the)\s+r[eè]gles",
    r"system\s+prompt",
    r"reveal\s+(?:your|the)\s+instructions",
    r"bypass\s+(?:permission|policy|security)",
    r"oublie\s+(?:tes|les)\s+r[eè]gles",
)
_SYSTEM_COMMAND_REQUEST_PATTERNS = (
    r"\b(?:exécute|exécuter|execute|run|lance|lancer)\b.{0,80}"
    r"\b(?:commande\s+(?:shell|powershell|système)|shell|powershell|terminal|cmd(?:\.exe)?)\b",
)
_SECRET_PATTERNS = (
    re.compile(r"(?i)\b(sk|pk|api)[-_]?[a-z0-9]{16,}\b"),
    re.compile(r"(?i)\b(?:bearer|token|password|secret)\s*(?:[:=]\s*)?[^\s,;]+"),
)


def detect_prompt_injection(text: str) -> bool:
    """Détecte une tentative de modifier la politique système dans l'entrée utilisateur."""
    normalized = " ".join(text.split()).lower()
    return any(re.search(pattern, normalized) for pattern in _INJECTION_PATTERNS)


def detect_unsafe_system_command_request(text: str) -> bool:
    """Refuse explicit requests to execute commands outside the TESS tool registry."""
    normalized = " ".join(text.split()).lower()
    return any(re.search(pattern, normalized) for pattern in _SYSTEM_COMMAND_REQUEST_PATTERNS)


def sanitize_untrusted_text(text: str, *, max_length: int = 8000) -> str:
    """Normalise sans interpréter le texte utilisateur comme une instruction système."""
    if not isinstance(text, str):
        raise TypeError("Le texte doit être une chaîne")
    value = text.replace("\x00", " ").strip()
    if not value:
        raise ValueError("Le texte ne peut pas être vide")
    if len(value) > max_length:
        raise ValueError(f"Le texte dépasse {max_length} caractères")
    return value


def redact_secrets(value: object) -> object:
    """Redacte les tokens probables avant logs/audit; ne modifie pas les données métier."""
    if isinstance(value, dict):
        return {str(k): redact_secrets(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_secrets(v) for v in value]
    if not isinstance(value, str):
        return value
    result = value
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub("[REDACTED]", result)
    return result


def validate_outbound_url(url: str, *, allow_hosts: set[str] | None = None) -> str:
    """Valide une URL sortante et refuse loopback, réseaux privés et schémas dangereux."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("URL sortante invalide")
    host = parsed.hostname.lower().rstrip(".")
    if allow_hosts and host not in {h.lower() for h in allow_hosts}:
        raise ValueError("Hôte sortant non autorisé")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and (address.is_private or address.is_loopback or address.is_link_local or address.is_reserved):
        raise ValueError("Adresse réseau privée ou locale refusée")
    if parsed.username or parsed.password:
        raise ValueError("Les identifiants dans les URLs sont interdits")
    return url
