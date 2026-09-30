"""
Point d'entrée TESS Platform API (FastAPI).

Le lifespan appelle `bootstrap.bootstrap_platform()` :
DB → agents → tools → event bus → orchestrator → audit → policy.

Usage :
    cd T.E.S.S
    pip install -r requirements.txt
    uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""

from core.api.app import create_app

app = create_app()
