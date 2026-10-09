# ADR-016 — Registre canonique de quatre agents métier

## Décision

Le runtime de production expose exactement quatre agents métier :

- `support-agent` — assistance, orientation, dossiers et suivi ;
- `city-agent` — ville, risques, signalements et urgences ;
- `market-agent` — B-Market et commerce ;
- `bank-agent` — services financiers autorisés.

Les modules historiques restent importables pendant la migration, mais ne sont
pas enregistrés par `bootstrap_tess`. Les capacités d'exécution restent dans
le Tools Registry et les intégrations; un agent n'accède jamais directement à
une base ou à un connecteur.

## Raisons

Le dépôt exposait simultanément 47 agents métier, 59 agents attendus au
bootstrap et 65 manifests. Cette duplication contredisait la mission, rendait
le routage ambigu et augmentait la surface de permissions.

## Compatibilité

Les anciens imports et le bootstrap legacy sont conservés temporairement pour
les tests et consommateurs de migration. Ils ne doivent pas être utilisés par
le chemin de production. Toute suppression physique ultérieure devra être
précédée d'une recherche de consommateurs et d'une migration versionnée.
