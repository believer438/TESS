# T.E.S.S. Tool Contract v0.1

Un tool est une capacité déclarée et contrôlée ; ce n'est pas un agent et ce
n'est pas un client fournisseur. Son manifeste est enregistré dans le Tool
Registry et son exécution passe par le Core.

## Contrat minimal

```json
{
  "tool_id": "bank.get_balance",
  "version": "1.0.0",
  "description": "Lit un solde via une connexion autorisée.",
  "input_schema": {"type": "object"},
  "output_schema": {"type": "object"},
  "permissions": ["banking:read"],
  "risk_level": "HIGH",
  "side_effects": false,
  "confirmation_required": false,
  "authentication_required": true,
  "timeout_ms": 5000,
  "retry_policy": "transient_only",
  "rate_limit": "10/minute"
}
```

## Règles de sécurité

1. `input_schema` et `output_schema` sont validés avant et après l'appel.
2. L'agent appelant doit figurer dans la liste autorisée du registre runtime.
3. Les permissions sont vérifiées dans le contexte du tenant, de l'utilisateur
   et de la mission.
4. `HIGH` et `CRITICAL` exigent une policy explicite ; les effets externes
   exigent une confirmation quand le manifeste le demande.
5. Les secrets fournisseur restent dans le service d'intégration et ne sont
   jamais transmis à l'agent ou au modèle.
6. Une réponse externe doit exposer son mode (`MOCK`, `SANDBOX` ou
   `PRODUCTION`) et son état de vérification.

## Idempotence et reprise

Les tools à effet de bord déclarent une stratégie idempotente ou sont refusés
par le runtime lorsqu'un retry est demandé. Un timeout produit `UNKNOWN` tant
que l'état externe n'a pas été vérifié ; il ne produit jamais un faux
`SUCCESS`.

## Publication

Le manifeste est versionné, possède un propriétaire et une procédure de retrait.
Une nouvelle version incompatible doit coexister avec l'ancienne pendant la
période de migration documentée. Les fixtures banque et e-commerce du dépôt
restent explicitement `MOCK`/`SANDBOX`.
