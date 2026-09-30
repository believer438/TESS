# Mobile Agent

Stub Python pour l'orchestration de l'interface mobile TESS.

## Rôle

- Coordonner l'état du **TessSheet** (collapsed / half / expanded)
- Router les messages chat mobile vers l'orchestrateur
- Fournir des hints de réponse UI sans effet secondaire (Phase 0)

## Fichiers

- `mobile_agent.py` — implémentation stub `MobileAgent`
- `__init__.py` — exports publics

## Usage

```python
from agents.mobile import MobileAgent, AgentHandleInput

agent = MobileAgent()
result = await agent.handle(AgentHandleInput(message="Bonjour TESS"))
```

## Intégration

Brancher sur FastAPI via le registre d'agents TESS Core. L'app mobile consomme `/api/v1/chat` côté gateway.
