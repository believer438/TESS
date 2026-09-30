# Validation humaine requise avant Phase 1

Les éléments suivants ne sont pas décidés automatiquement :

1. fournisseur d'identité OAuth/OIDC et modèle de responsabilité ;
2. juridictions et obligations de protection des données ;
3. premier fournisseur bancaire et protocole de délégation ;
4. premier fournisseur e-commerce et périmètre d'achat ;
5. broker de production et garanties de livraison ;
6. disponibilité réelle de PostGIS, recherche et object storage ;
7. SLO, RPO et RTO de production ;
8. rôles humains habilités à approuver les actions à haut risque ;
9. politique de rétention et suppression par domaine sensible ;
10. critères d'activation d'un agent en staging puis en production.

Tant que ces points ne sont pas validés, les manifests restent `PLANNED` ou
`DISABLED` et les intégrations restent en `MOCK`.
