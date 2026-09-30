# Analyse — contradictions et dépendances

## Contradictions détectées

| Sujet | Tension | Décision de Phase 0 | Validation humaine |
|---|---|---|---|
| Indépendance de chaque module / absence de sur-architecture | La demande demande que rien ne bloque rien, la spécification refuse les microservices artificiels | Indépendance par contrats et ownership ; processus séparés seulement quand le scaling, le risque ou l'isolation le justifie | Oui, avant découpage opérationnel |
| Modular monolith / services indépendants | Le Core est initialement un modular monolith, mais le plan liste plusieurs services | Core modulaire avec frontières extractibles ; pas de réseau entre modules tant qu'il n'y a pas de besoin | Oui, pour chaque extraction |
| `COMPLETED` / `SUCCESS` | Mission et opérations utilisent deux vocabulaires | Mission = cycle détaillé ; task/integration = cycle générique ; mapping explicite | Non si le mapping est accepté |
| `integrations/` service / `integrations/` adaptateurs | Le plan emploie le même nom pour deux niveaux | `services/integrations` = façade/runtime ; `integrations/*` = adaptateurs versionnés | Non |
| PostgreSQL / PostGIS / moteur geo séparé | Le stockage géospatial n'est pas toujours disponible en local | PostgreSQL relationnel en base ; extension geo optionnelle, derrière un contrat | Oui pour le fournisseur geo |
| Queue non définie | Redis, Kafka, NATS et RabbitMQ sont cités comme options | Redis en développement via un adapter remplaçable ; aucune dépendance applicative directe | Oui avant production |
| OAuth/OIDC / fournisseur concret | Le protocole est demandé mais le fournisseur n'est pas choisi | Interface Identity Provider neutre ; aucune implémentation de connexion en Phase 0 | Oui, avant Phase 1 |
| Banking/e-commerce réels / mocks | Les intégrations sont prévues mais aucune API n'est fournie | Mocks et sandboxes nommés explicitement, aucune confirmation réelle | Oui avant tout accès réel |

## Dépendances structurantes

1. Les contrats partagés précèdent les implémentations des apps, services,
   agents et workers.
2. Le registre de capacités précède l'orchestrateur dynamique.
3. Permissions, policies et audit précèdent les agents à risque élevé.
4. L'authentification et le consentement précèdent les intégrations.
5. Le modèle d'événements précède les workers et la synchronisation offline.
6. Les migrations précèdent toute donnée métier persistée.
7. L'observabilité est transversale et ne doit pas dépendre d'un agent.

## Non-bloquants prévus

Chaque dossier peut avancer sur ses contrats et fixtures sans démarrer les
autres domaines. Les dépendances runtime sont représentées par interfaces,
manifests et événements ; les appels réels restent désactivés.
