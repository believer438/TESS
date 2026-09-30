# Onboarding — Ajouter un nouvel agent en 1 jour

Guide développeur pour intégrer un agent TESS **sans modifier l'orchestrateur Core**.  
Aligné sur la spec master (§20, §137) et le code Python actuel.

---

## Prérequis (30 min)

1. Lire `AGENTS.md` (racine) et `docs/architecture.md`
2. Lire le manifest d'un agent similaire dans `agents/manifests/`
3. Vérifier la squad cible dans `docs/team/README.md`

---

## Planning journée type

| Heure | Tâche | Livrable |
|-------|-------|----------|
| 09:00 | Spec + manifest draft | `agents/specs/<id>.yaml` |
| 10:00 | Stub agent Python | `agents/<domain>/<id>.py` |
| 11:00 | Enregistrement registre | `agents/<domain>/__init__.py`, `agents/index.py` |
| 13:00 | Tools + permissions | `DEFAULT_TOOLS` ou bootstrap tools |
| 14:00 | Tests unitaires | `agents/tests/test_<domain>.py` |
| 15:00 | Génération manifest | `tools/generate_manifests.py` |
| 16:00 | Validation + doc | PR, checklist sécurité |

---

## Étape 1 — Créer la spec (optionnel mais recommandé)

```yaml
# agents/specs/mon-agent.yaml
id: mon-agent
name: MonAgent
domain: mon-domaine
version: 0.1.0
phase: 0
risk_level: LOW
description: Courte description du rôle.
permissions:
  - mon-domaine:read
tools:
  - mon_tool
can:
  - faire X via tools déclarés
cannot:
  - accéder directement aux intégrations externes
  - confirmer paiement ou urgence sans PolicyEngine
workflows:
  - id: mon_workflow
    steps:
      - intent
      - tool_call
      - response
status: PLANNED
```

---

## Étape 2 — Implémenter le stub agent

Utiliser la factory Phase 0 pour un premier jet rapide :

```python
# agents/mon-domaine/mon_agent.py
from agents.base.factory import CreateAgentStubOptions, create_agent_stub

mon_agent = create_agent_stub(
    CreateAgentStubOptions(
        id="mon-agent",
        name="MonAgent",
        domain="mon-domaine",
        description="Description claire du périmètre.",
        permissions=["mon-domaine:read"],
        tools=["mon_tool"],
        scope=["mon-domaine"],
        risk_level="LOW",
        keywords=["mot-clé1", "mot-clé2"],
    )
)
```

Pour une logique métier réelle, étendre `BaseAgent` (voir `agents/emergency/emergency_agent.py`).

---

## Étape 3 — Enregistrer dans le domaine

```python
# agents/mon-domaine/__init__.py
from .mon_agent import mon_agent

MON_DOMAINE_AGENTS = [mon_agent]

__all__ = ["MON_DOMAINE_AGENTS", "mon_agent"]
```

```python
# agents/index.py — ajouter l'import et étendre ALL_AGENTS
from agents.mon_domaine import MON_DOMAINE_AGENTS

ALL_AGENTS: list[AgentPlugin] = [
    # ... existants
    *MON_DOMAINE_AGENTS,
]
```

---

## Étape 4 — Déclarer les tools

Dans `agents/index.py` → `DEFAULT_TOOLS`, ou au bootstrap :

```python
ToolDefinition(
    tool_id="mon_tool",
    name="Mon Tool",
    description="Action contrôlée par PolicyEngine",
    agent_ids=["mon-agent"],
    permissions=["mon-domaine:read"],
    risk_level="LOW",
    confirmation_required=False,
    input_schema={"type": "object"},
    output_schema={"type": "object"},
)
```

**Règle :** Agent → Tool → Integration → API externe. Jamais de SQL ou shell arbitraire.

---

## Étape 5 — Mini-orchestrateur (si domaine multi-agents)

Si le domaine a déjà un `*-orchestrator`, ajouter le sous-agent dans `_sub_agents` :

```python
# agents/mon-domaine/orchestrator.py
mon_orchestrator = MiniOrchestrator(
    _id="mon-domaine-orchestrator",
    _sub_agents=[..., mon_agent],
    ...
)
```

Mettre à jour `ORCHESTRATOR_MEMBERS` dans `tools/generate_manifests.py` pour les dependencies.

---

## Étape 6 — Générer le manifest

```bash
cd T.E.S.S
PYTHONPATH=. python tools/generate_manifests.py
```

Vérifier : `agents/manifests/mon-agent.yaml` et entrée dans `registry.json`.

---

## Étape 7 — Tests

```python
# agents/tests/test_mon_domaine.py
import pytest
from agents.base.agent import AgentHandleInput
from agents.mon_domaine.mon_agent import mon_agent

@pytest.mark.asyncio
async def test_mon_agent_accepts_intent():
    result = await mon_agent.handle(
        AgentHandleInput(
            intent="demande test",
            context={"user_permissions": ["mon-domaine:read"]},
            mission_id="mis_test",
        )
    )
    assert result.status == "ACCEPTED"
    assert result.agent_id == "mon-agent"
```

Lancer :

```bash
PYTHONPATH=. pytest agents/tests/ -q
PYTHONPATH=. python tools/validate_agents.py
```

---

## Étape 8 — Checklist sécurité (obligatoire)

- [ ] Permissions **least privilege** — pas de `*` sauf orchestrateur urgence validé
- [ ] Tools à `confirmation_required=True` si effet de bord (paiement, appel, alerte)
- [ ] `cannot` explicite : pas d'accès DB externe, pas de contournement PolicyEngine
- [ ] Pas de secrets dans le code — variables d'environnement / Secret Manager
- [ ] Audit log pour actions sensibles
- [ ] Revue pair + domain expert si juridique / médical / finance

---

## Étape 9 — Activation staging → production

1. **Staging** — enregistrement Agent Registry, health check OK
2. **Evaluation** — 20+ scénarios (spec §115) si domaine HIGH/CRITICAL
3. **Feature flag** — rollout progressif 5% → 100%
4. **Production** — activation après approbation ops + sécurité

---

## Anti-patterns (interdits)

| ❌ Ne pas faire | ✅ Faire à la place |
|----------------|---------------------|
| `if intent == "medical": use MedicalAgent` dans l'orchestrateur | Capability matching via Agent Registry |
| Agent appelle directement API banque | BankingAgent → Tool → BankingIntegration |
| Modifier 50 fichiers pour une feature | Changement focalisé + manifest |
| Réponse « paiement réussi » sans vérification API | Result verification |
| Agent avec tous les pouvoirs par défaut | Permissions explicites au registration |

---

## Ressources

- [Annuaire agents](agent_directory.md)
- [Organigramme squads](team/README.md)
- [Roadmap phases 1–5](roadmap.md)
- Manifests : `agents/manifests/`
- Specs planifiées : `agents/specs/`
- Script : `tools/generate_manifests.py`

**Objectif :** un nouvel agent ajouté en **≤ 1 jour ouvré**, testé, manifesté, sans toucher au cœur TESS.
