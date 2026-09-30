"""Phase 0 AI Gateway boundary.

Agents do not select providers and no model call is made here. The service
only publishes the contract for approved model roles and refuses inference
until routing, safety filters, quotas and cost accounting are implemented.
"""

from __future__ import annotations

import os
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

SERVICE_VERSION = os.getenv("TESS_SERVICE_VERSION", "0.1.0")

app = FastAPI(
    title="TESS AI Gateway",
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
    response.headers["cache-control"] = "no-store"
    return response


@app.get("/health", tags=["platform"])
async def health() -> dict[str, str]:
    return {"service": "ai-gateway", "status": "ONLINE", "version": SERVICE_VERSION}


@app.get("/ready", tags=["platform"])
async def ready() -> dict[str, str]:
    return {"service": "ai-gateway", "status": "READY", "phase": "ARCHITECTURE_ONLY"}


@app.get("/internal/v1/model-roles", tags=["contracts"])
async def model_roles() -> dict[str, list[str] | str]:
    return {
        "status": "DECLARED_NOT_CONNECTED",
        "roles": ["fast", "reasoning", "vision", "speech", "embedding", "offline"],
    }


@app.post("/internal/v1/inference", tags=["contracts"])
async def inference_reserved(request: Request) -> JSONResponse:
    request_id = request.headers.get("x-request-id") or f"req_{uuid4().hex}"
    return JSONResponse(
        status_code=501,
        content={
            "code": "AI_ROUTING_NOT_ENABLED",
            "message": "Provider routing, safety filters and cost controls are not enabled in Phase 0.",
            "request_id": request_id,
        },
        headers={"x-request-id": request_id, "cache-control": "no-store"},
    )