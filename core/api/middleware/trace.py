"""Corrélation HTTP — IDs sûrs et propagés sur chaque réponse."""

from __future__ import annotations

import re
from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

_SAFE_TRACE_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _trace_id(value: str | None, prefix: str) -> str:
    if value and _SAFE_TRACE_ID.fullmatch(value):
        return value
    return f"{prefix}_{uuid4().hex[:16]}"


class TraceMiddleware(BaseHTTPMiddleware):
    """Ajoute request/correlation IDs sans faire confiance aux headers entrants."""

    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = _trace_id(request.headers.get("X-Request-Id"), "req")
        correlation_id = _trace_id(
            request.headers.get("X-Correlation-Id"), "corr"
        )
        request.state.request_id = request_id
        request.state.correlation_id = correlation_id
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        response.headers["X-Correlation-Id"] = correlation_id
        return response
