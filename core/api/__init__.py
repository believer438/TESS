"""API Gateway FastAPI — point d'entrée HTTP/WebSocket TESS."""

__all__ = ["create_app"]


def __getattr__(name: str):
    if name == "create_app":
        from core.api.app import create_app

        return create_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
