"""Factory FastAPI — lifespan, CORS, middleware, routeurs."""

from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core.api.config import Settings, get_settings
from core.api.middleware.auth import AuthMiddleware
from core.api.middleware.rate_limit import RateLimitMiddleware
from core.api.middleware.trace import TraceMiddleware
from core.api.routes import api_router
from core.api.routes.internal_events import router as internal_events_router
from core.api.websocket import ws_router
from core.config.settings import get_settings as get_tess_settings
from core.identity import identity_router
from core.tasks.runtime import TaskRuntime


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    from bootstrap import bootstrap_platform, shutdown_platform

    platform = await bootstrap_platform()
    app.state.tess = platform.to_app_state()
    app.state.platform = platform
    yield
    await shutdown_platform(platform)
    app.state.tess = None
    app.state.platform = None


def _resolve_cors_origins(cfg: Settings) -> list[str]:
    # Les credentials ne doivent jamais être associés à une origine wildcard.
    # Le filtrage reste actif même si un déploiement désactive cors_strict.
    origins = [origin for origin in cfg.cors_origins if origin != "*"]
    return origins or ["http://localhost:3000"]


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    tess_cfg = get_tess_settings()

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        description=(
            "API Gateway TESS — point d'entrée unique. "
            "Les agents ne communiquent pas directement avec les services externes."
        ),
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.state.settings = cfg
    app.state.tool_invocation_runtime = TaskRuntime()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_resolve_cors_origins(cfg),
        allow_credentials=tess_cfg.security.cors_allow_credentials,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Accept",
            "Authorization",
            "Cache-Control",
            "X-API-Key",
            "Content-Type",
            "X-Request-Id",
            "X-Correlation-Id",
            "X-Session-Id",
            "X-Tess-Service-Key",
        ],
        expose_headers=["X-Request-Id", "X-Correlation-Id", "X-RateLimit-Limit", "X-RateLimit-Remaining"],
    )
    app.add_middleware(TraceMiddleware)
    app.add_middleware(
        RateLimitMiddleware,
        settings=cfg,
        max_requests=cfg.rate_limit_max_requests,
        window_seconds=cfg.rate_limit_window_seconds,
    )
    app.add_middleware(AuthMiddleware, settings=cfg)

    app.include_router(identity_router)
    app.include_router(api_router, prefix=cfg.api_prefix)
    app.include_router(internal_events_router)
    app.include_router(ws_router, prefix="/ws", tags=["websocket"])

    @app.get("/", tags=["root"])
    async def root() -> dict:
        return {
            "service": "tess-api-gateway",
            "version": cfg.app_version,
            "api": cfg.api_prefix,
            "websocket": "/ws/chat",
            "docs": "/docs",
        }

    return app
