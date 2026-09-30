"""Initialisation des services réels pour AppState — délègue à bootstrap.py."""

from __future__ import annotations

from bootstrap import bootstrap_platform
from core.api.state import AppState


async def create_app_state() -> AppState:
    """Assemble et initialise tous les services TESS pour l'API Gateway."""
    platform = await bootstrap_platform()
    return platform.to_app_state()
