"""
TESS Identity Service — identité centrale, auth JWT, sessions, organisations.

Point d'entrée :
    from core.identity import create_app, identity_router
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core.database import db_manager
from core.config import get_settings

from .routes import router as identity_router


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    db_manager.connect()
    yield
    await db_manager.disconnect()


def create_app() -> FastAPI:
    """Factory FastAPI — montée par l'API Gateway ou déploiement autonome."""
    settings = get_settings()
    origins = [origin for origin in settings.api.cors_origins if origin != "*"]
    if not origins:
        origins = ["http://localhost:3000"]
    app = FastAPI(
        title="TESS Identity Service",
        version="0.1.0",
        description="Identité centrale TESS — auth, sessions, devices, organisations, OAuth2.",
        lifespan=_lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=settings.security.cors_allow_credentials,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-API-Key",
            "X-Request-Id",
            "X-Correlation-Id",
        ],
    )
    app.include_router(identity_router)
    return app


__all__ = [
    "create_app",
    "identity_router",
    "TessIdentityContext",
]

from .context import TessIdentityContext  # noqa: E402
