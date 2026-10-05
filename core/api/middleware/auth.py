"""Authentification de frontière pour l'API Gateway."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from core.api.config import Settings
from core.security.api_keys import authenticate_api_key

_PUBLIC_PATHS = frozenset(
    {
        "/",
        "/docs",
        "/redoc",
        "/openapi.json",
        "/api/v1/health",
        "/api/v1/health/live",
        "/api/v1/health/ready",
        "/auth/login",
        "/auth/refresh",
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/refresh",
        "/api/v1/chat",
        "/api/v1/chat/message",
        "/api/v1/chat/stream",
    }
)


class AuthMiddleware(BaseHTTPMiddleware):
    """Valide le bearer token avant les routes protégées.

    La validation réelle reste déléguée à ``IdentityService``. Le bypass n'est
    jamais activé par défaut et est uniquement prévu pour un environnement de
    développement explicite.
    """

    def __init__(self, app, *, settings: Settings) -> None:
        super().__init__(app)
        self.settings = settings

    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        chat_public = path in {
            "/api/v1/chat",
            "/api/v1/chat/message",
            "/api/v1/chat/stream",
        }
        # Chat is intentionally usable as a restricted guest, but a supplied
        # bearer token must still be validated. The old early return treated
        # every chat request as anonymous, which silently disabled durable
        # history and authenticated permissions even for logged-in users.
        public_without_auth = (
            path in _PUBLIC_PATHS
            and not chat_public
        )
        if (
            not self.settings.auth_required
            or public_without_auth
            or path.startswith("/api/v1/webhooks/")
            or path == "/internal/v1/events/dispatch"
            or request.method == "OPTIONS"
        ):
            return await call_next(request)

        auth_header = request.headers.get("Authorization", "")
        token = auth_header[7:].strip() if auth_header.startswith("Bearer ") else ""
        user = None

        api_key = request.headers.get("X-API-Key", "").strip()
        if api_key:
            user = authenticate_api_key(api_key, self.settings.api_keys)

        if user is None and token:
            platform = getattr(request.app.state, "tess", None)
            identity = getattr(platform, "identity", None)
            if identity is not None:
                user = await identity.validate_token(token)

        if user is None and (self.settings.auth_dev_bypass or chat_public):
            request.state.user = None
            return await call_next(request)

        if user is None:
            return JSONResponse(
                status_code=401,
                content={"detail": "Authentification requise"},
                headers={"WWW-Authenticate": "Bearer"},
            )

        request.state.user = user
        return await call_next(request)
