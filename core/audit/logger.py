"""AuditLogger async — journalisation des actions sensibles."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from core.audit.backends import AuditBackend, resolve_audit_backend
from core.audit.models import AuditLogEntry, AuditResult

logger = logging.getLogger(__name__)

_SENSITIVE_PATTERNS = (
    re.compile(r"password", re.I),
    re.compile(r"pin", re.I),
    re.compile(r"token", re.I),
    re.compile(r"secret", re.I),
    re.compile(r"private[_-]?key", re.I),
)


def _sanitize_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Retire les champs sensibles des métadonnées d'audit."""
    sanitized: dict[str, Any] = {}
    for key, value in metadata.items():
        if any(p.search(key) for p in _SENSITIVE_PATTERNS):
            sanitized[key] = "[REDACTED]"
        elif isinstance(value, str) and len(value) > 512:
            sanitized[key] = value[:512] + "…"
        else:
            sanitized[key] = value
    return sanitized


class AuditLogger:
    """Logger d'audit asynchrone avec buffer et flush périodique."""

    def __init__(
        self,
        backend: AuditBackend | None = None,
        *,
        auto_flush_interval: float | None = None,
    ) -> None:
        self._backend = backend if backend is not None else resolve_audit_backend()
        self._auto_flush_interval = auto_flush_interval
        self._flush_task: asyncio.Task[None] | None = None
        self._closed = False

    @property
    def backend(self) -> AuditBackend:
        return self._backend

    async def start(self) -> None:
        if self._auto_flush_interval and self._flush_task is None:
            self._flush_task = asyncio.create_task(self._auto_flush_loop())

    async def close(self) -> None:
        self._closed = True
        if self._flush_task:
            self._flush_task.cancel()
            try:
                await self._flush_task
            except asyncio.CancelledError:
                pass
        await self.flush()

    async def log(self, entry: AuditLogEntry) -> None:
        if self._closed:
            raise RuntimeError("AuditLogger fermé")

        safe_entry = AuditLogEntry(
            audit_id=entry.audit_id,
            who=entry.who,
            what=entry.what,
            when=entry.when,
            where=entry.where,
            why=entry.why,
            which_agent=entry.which_agent,
            which_tool=entry.which_tool,
            result=entry.result,
            request_id=entry.request_id,
            correlation_id=entry.correlation_id,
            mission_id=entry.mission_id,
            policy_id=entry.policy_id,
            authorization_id=entry.authorization_id,
            metadata=_sanitize_metadata(entry.metadata),
        )
        await self._backend.write(safe_entry)
        logger.debug("audit logged: %s %s", safe_entry.what, safe_entry.result.value)

    async def log_action(
        self,
        *,
        who: str,
        what: str,
        where: str,
        why: str,
        which_agent: str | None = None,
        which_tool: str | None = None,
        result: AuditResult = AuditResult.SUCCESS,
        request_id: str = "",
        correlation_id: str = "",
        mission_id: str | None = None,
        policy_id: str | None = None,
        authorization_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuditLogEntry:
        entry = AuditLogEntry.create(
            who=who,
            what=what,
            where=where,
            why=why,
            which_agent=which_agent,
            which_tool=which_tool,
            result=result,
            request_id=request_id,
            correlation_id=correlation_id,
            mission_id=mission_id,
            policy_id=policy_id,
            authorization_id=authorization_id,
            metadata=metadata,
        )
        await self.log(entry)
        return entry

    async def flush(self) -> None:
        await self._backend.flush()

    async def _auto_flush_loop(self) -> None:
        interval = self._auto_flush_interval or 5.0
        while not self._closed:
            await asyncio.sleep(interval)
            try:
                await self.flush()
            except Exception:
                logger.exception("Échec flush audit")
