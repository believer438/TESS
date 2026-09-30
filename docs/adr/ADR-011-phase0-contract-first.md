# ADR-011 — Phase 0 contract-first et fail-closed

- **Statut :** accepté pour la Phase 0
- **Date :** 2026-09-23

## Contexte

TESS doit accueillir plusieurs agents, services, workers et intégrations sans
devenir un monolithe qui donne tous les pouvoirs à un modèle. La spécification
demande explicitement de générer d'abord l'architecture, les contrats, les
migrations et les squelettes, puis d'arrêter avant les fonctionnalités métier.

## Décision

1. Les frontières sont définies par des contrats Pydantic, JSON Schema et
   OpenAPI versionnés.
2. Les services de Phase 0 exposent uniquement santé, readiness et metadata de
   contrat.
3. Les opérations métier non implémentées répondent `501` avec un code stable.
4. Les actions sensibles seront fail-closed jusqu'à policy, permission,
   consentement/approbation, idempotence, vérification et audit.
5. PostgreSQL porte les métadonnées de plateforme ; Redis et workers restent
   des dépendances séparées.

## Conséquences

Le dépôt est moins spectaculaire qu'une démo d'agent autonome, mais il évite
les fausses confirmations, les contrats implicites, les secrets dans le modèle
et le verrouillage à un fournisseur. La Phase 1 peut implémenter TESS Core sans
réécrire les agents ni les clients.

## Rejeté

- microservices artificiels pour chaque table ;
- agent unique omnipotent ;
- appels directs d'intégration depuis un agent ;
- exécution shell/SQL générée par un modèle ;
- paiement, appel ou urgence simulés comme réels.