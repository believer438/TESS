# Tools

Les tools sont des capacités schema-first. Les tools avec effets secondaires
sont `side_effects: true`, exigent une policy et ne sont jamais invoqués à
partir de texte libre non validé.

## UX

- `node tools/ux-audit.mjs` — audit structure frontend, tokens, emojis, typographie (voir `docs/ux/evaluation-framework.md`)

## Certification locale

```bash
python tools/certify_tool.py tools/examples/demo-tool.yaml --pretty
```

Le rapport JSON vérifie le schéma `packages/contracts`, les niveaux de risque,
l'authentification et les garde-fous de confirmation. Le code de sortie `0`
indique un contrat valide ; `2` indique un échec de certification.
