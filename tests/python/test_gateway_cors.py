from core.api.app import _resolve_cors_origins, create_app
from core.api.config import Settings


def test_gateway_cors_filters_wildcard_even_when_strict_mode_is_disabled() -> None:
    cfg = Settings(cors_origins=["*"], cors_strict=False)
    assert _resolve_cors_origins(cfg) == ["http://localhost:3000"]


def test_gateway_cors_has_no_wildcard_methods_or_headers() -> None:
    app = create_app(Settings(cors_origins=["*"], cors_strict=False))
    cors = next(
        middleware
        for middleware in app.user_middleware
        if middleware.cls.__name__ == "CORSMiddleware"
    )
    assert "*" not in cors.kwargs["allow_origins"]
    assert "*" not in cors.kwargs["allow_methods"]
    assert "*" not in cors.kwargs["allow_headers"]
