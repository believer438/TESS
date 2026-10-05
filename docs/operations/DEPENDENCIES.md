# Dépendances Python T.E.S.S.

## Sources de vérité

- `pyproject.toml` décrit le paquet Python principal et ses groupes optionnels.
- `requirements.txt` est le manifeste runtime utilisé par Docker et la CI.
- Les `pyproject.toml` de `services/` et `workers/` restent autonomes : ils
  ne sont pas mélangés avec le runtime Core.

## Installation

Depuis `ia/` :

```powershell
python -m pip install -r requirements.txt
python -m pip install -e ".[dev]"
```

La première commande installe l'API, le gateway LLM, la persistance,
l'authentification, les uploads multipart et les clients HTTP. La seconde
ajoute uniquement les outils de développement et de test.

## Règles d'organisation

- Toute dépendance importée par le serveur doit être dans
  `[project.dependencies]`, jamais uniquement dans un extra `dev`.
- `requirements.txt` doit rester aligné avec ces dépendances runtime.
- Une nouvelle dépendance doit être ajoutée au manifeste du sous-projet qui
  l'utilise, puis vérifiée par `pip install --dry-run` et les tests.
- Les lockfiles JavaScript des applications restent propres à leur application;
  ils ne doivent pas être remplacés par le lockfile Python.

## Inventaire des sous-projets Python

| Projet | Manifeste | Rôle | Dépendances externes |
|---|---|---|---|
| Core TESS | `pyproject.toml` + `requirements.txt` | API, orchestration, données et intégrations | runtime complet |
| Identity | `core/identity/requirements.txt` | déploiement Identity autonome | FastAPI, SQLAlchemy, asyncpg, JWT, bcrypt |
| Contracts | `packages/contracts/python/pyproject.toml` | contrats Pydantic versionnés | Pydantic uniquement |
| SDK Python | `packages/sdk-python/pyproject.toml` | SDK provider-neutral | aucune dépendance runtime |
| AI Gateway | `services/ai-gateway/pyproject.toml` | frontière HTTP LLM | FastAPI, Uvicorn |
| API Gateway | `services/api-gateway/pyproject.toml` | frontière HTTP API | FastAPI, Uvicorn |
| Worker Runtime | `workers/runtime/pyproject.toml` | cycle de vie des workers | Core fourni par l’environnement workspace |

Les manifests des services et packages ne sont pas fusionnés dans le
`requirements.txt` du Core : chacun reste installable séparément. Les versions
du sous-projet Identity sont alignées sur le runtime principal.

## État vérifié

Le runtime principal contient maintenant FastAPI/Uvicorn, SQLAlchemy,
PostgreSQL/asyncpg, Redis, HTTPX, Pydantic, validation email, JWT, hachage
bcrypt, multipart et YAML. Les dépendances sont dédupliquées dans
`pyproject.toml`; l'installation dry-run de `requirements.txt` résout sans
conflit.
