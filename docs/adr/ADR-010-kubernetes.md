# ADR-010 — Kubernetes préparé mais non requis localement

## Contexte

La cible prévoit autoscaling et rolling updates, mais la Phase 0 doit rester
simple à démarrer.

## Décision

Docker Compose fournit les dépendances locales. Des manifests Kubernetes
illustrent les frontières et probes, sans rendre le développement dépendant
d'un cluster.

## Conséquences

Le passage à Kubernetes demandera une validation des SLO, du broker, du
stockage, du réseau et des secrets ; aucun déploiement production n'est
impliqué par ces fichiers.
