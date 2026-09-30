# Routage TESS → B-Market

## Chemin officiel

Une demande marketplace suit désormais un seul chemin contrôlé :

```text
POST /api/v1/chat/message
  → OrchestratorService
  → TessOrchestrator
  → IntentEngine (domain=commerce)
  → commerce-orchestrator
  → product-search-agent
  → ToolRegistry (outil allowlisté)
  → ecommerce connector
  → BMarketProvider ou EcommerceMockProvider
```

Le frontend B-Market n'appelle pas directement un agent et ne choisit jamais
le prix, le stock ou les permissions. Il appelle son backend, qui appelle TESS
avec le contexte de session et le bearer token.

## Choix de l'agent

`IntentEngine` classe les requêtes produit dans le domaine `commerce` et
demande `commerce-orchestrator`. Le mini-orchestrateur délègue ensuite :

- `product-search-agent` pour la recherche catalogue ;
- `bmarket-assistant-agent` pour les lectures et prévisualisations B-Market ;
- `marketplace-agent` pour une demande orientée boutiques/vendeurs ;
- les agents commande/livraison pour les capacités correspondantes.

Le coordinateur ne possède pas de permission spéciale et n'exécute pas de
connecteur directement. Le `ToolRegistry` reste la frontière obligatoire.

Les capacités actuellement exposées sont : recherche et fiche produit, offres,
Buy Box, catégories, marques, panier courant, aperçu de prix, validation de
coupon, score Rating Engine et avis publiés. Les prévisualisations, validations
et consultations de notes ne réservent rien et ne déclenchent aucun paiement.

Les opérations qui modifient un panier, réservent un coupon, créent une
commande ou déclenchent un paiement restent séparées et soumises à la couche
de confirmation/action gate.

## Permissions et connexion

Le contexte utilisateur est propagé à la tâche sous `user_id` et
`user_permissions`. Le tool `search_product` exige `commerce:read` ; le
wildcard `*`, ainsi que les permissions de namespace prévues par le registre,
sont évalués par le registre et non par l'agent.

L'intégration B-Market utilise `TESS_CONNECTOR_ECOMMERCE_API_URL` et
`TESS_CONNECTOR_ECOMMERCE_API_KEY` côté serveur. Si l'intégration n'est pas
configurée, la réponse est explicitement `MOCK` et marquée comme fixture
synthétique. Aucun achat ni paiement n'est exécuté par cette route.

## Contrat de réponse

La réponse chat conserve le résumé humain dans `reply` et expose les données
vérifiées dans `data.execution_results`. Pour une recherche réussie,
`data.products` contient les produits retournés par le connecteur. Le champ
`source`, le mode `PRODUCTION`/`MOCK`, `verified` et l'avertissement éventuel
sont conservés dans la sortie de l'agent.

## Garde-fous

- le planificateur ne marque plus les tâches comme terminées pendant le calcul
  des vagues ;
- le graphe d'exécution utilise un snapshot afin d'éviter les statuts prématurés ;
- un agent sans heartbeat initial n'est pas considéré hors ligne ;
- les permissions sont contrôlées deux fois : délégation Core puis ToolRegistry ;
- les demandes non autorisées sont rejetées sans que l'agent puisse s'accorder
  lui-même une permission.

## Sélection économique des outils

Avant tout appel, TESS classe localement la demande, choisit la capability
correspondante et filtre l'outil par agent et permissions. Les prérequis sont
ensuite contrôlés avant le réseau. Un `query` est transmis uniquement à la
recherche catalogue ; les autres outils reçoivent seulement leurs champs
nécessaires. Si une donnée indispensable manque, TESS pose une seule question
et place la mission en `WAITING_HUMAN` au lieu d'appeler inutilement un outil.

Cette sélection déterministe limite le contexte, les appels et les tokens. Les
actions critiques restent hors de cet agent de lecture et doivent passer par
un agent métier dédié, l'Authorization Service, l'Action Gate, l'idempotence
et une confirmation explicite.

## Vérification

Les tests de routage couvrent :

1. classification `commerce` ;
2. délégation `commerce-orchestrator → product-search-agent` ;
3. exécution réelle du tool via le registre ;
4. permissions explicites et wildcard ;
5. retour de résultats catalogue.

Les connecteurs Offer, Pricing, Inventory, Shipping, Cart, Orders et Payments
ne sont pas encore exposés comme tools TESS actifs dans cette route ; ils
doivent être ajoutés séparément lorsqu'ils seront réellement disponibles côté
B-Market.
