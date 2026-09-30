"""Vérification provider-neutral de clés API configurées par environnement."""

from __future__ import annotations

import hmac
from dataclasses import dataclass

from core.api.schemas import UserContext


@dataclass(frozen=True)
class ApiKeyRecord:
    key_id: str
    secret: str
    scopes: tuple[str, ...]


def parse_api_key_records(entries: list[str]) -> tuple[ApiKeyRecord, ...]:
    """Parse `key_id=secret|scope1,scope2`; les secrets restent en mémoire uniquement."""
    records: list[ApiKeyRecord] = []
    for entry in entries:
        left, separator, raw_scopes = entry.partition("|")
        key_id, equals, secret = left.partition("=")
        if not separator or not equals or not key_id or not secret:
            continue
        scopes = tuple(scope.strip() for scope in raw_scopes.split(",") if scope.strip())
        records.append(ApiKeyRecord(key_id=key_id, secret=secret, scopes=scopes))
    return tuple(records)


def authenticate_api_key(presented: str, entries: list[str]) -> UserContext | None:
    """Authentifie `key_id.secret`; ne révèle pas si l'id ou le secret est faux."""
    key_id, separator, secret = presented.partition(".")
    if not separator or not key_id or not secret:
        return None
    for record in parse_api_key_records(entries):
        if hmac.compare_digest(record.key_id, key_id) and hmac.compare_digest(record.secret, secret):
            return UserContext(
                user_id=f"app:{record.key_id}",
                session_id=f"api:{record.key_id}",
                roles=["application"],
                permissions=list(record.scopes),
            )
    return None
