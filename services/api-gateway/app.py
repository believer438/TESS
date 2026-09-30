"""Phase 0 API Gateway.

Only health, readiness and contract metadata are exposed. Domain operations
remain deliberately unavailable until their phase, policy and tests exist.
"""

from __future__ import annotations

import os
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

SERVICE_VERSION = os.getenv("TESS_SERVICE_VERSION", "0.1.0")

app = FastAPI(
    title="TESS API Gateway",
    version=SERVICE_VERSION,
    docs_url=None,
    redoc_url=None,
    openapi_url="/internal/openapi.json",
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or f"req_{uuid4().hex}"
    response = await call_next(request)
    response.headers["x-request-id"] = request_id
    response.headers["x-content-type-options"] = "nosniff"
    response.headers["x-frame-options"] = "DENY"
    response.headers["referrer-policy"] = "no-referrer"
    response.headers["cache-control"] = "no-store"
    return response


@app.get("/health", tags=["platform"])
async def health() -> dict[str, str]:
    return {"service": "api-gateway", "status": "ONLINE", "version": SERVICE_VERSION}


@app.get("/ready", tags=["platform"])
async def ready() -> dict[str, str]:
    return {"service": "api-gateway", "status": "READY", "phase": "ARCHITECTURE_ONLY"}


@app.get("/metrics", tags=["platform"])
async def metrics() -> dict[str, str | int]:
    return {
        "service": "api-gateway",
        "requests_total": 0,
        "note": "Metrics exporter is reserved for the observability phase.",
    }


@app.get("/api/v1/architecture", tags=["contracts"])
async def architecture_contract() -> dict[str, str | list[str]]:
    return {
        "api_version": "v1",
        "status": "CONTRACT_ONLY",
        "available_surfaces": ["health", "ready", "metrics", "architecture"],
        "blocked_until_phase": "TESS_CORE",
    }


@app.api_route(
    "/api/v1/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    include_in_schema=False,
)
async def reserved_domain_route(request: Request, path: str) -> JSONResponse:
    request_id = request.headers.get("x-request-id") or f"req_{uuid4().hex}"
    return JSONResponse(
        status_code=501,
        content={
            "code": "PHASE_0_CONTRACT_ONLY",
            "message": "This TESS domain operation is not enabled in Phase 0.",
            "request_id": request_id,
            "path": f"/api/v1/{path}",
        },
        headers={"x-request-id": request_id, "cache-control": "no-store"},
    )
