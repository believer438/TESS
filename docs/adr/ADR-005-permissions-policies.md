# ADR-005 — Autorisation séparée de l'identité

## Contexte

La spécification distingue authentification, autorisation, permissions,
policies, risque et validation utilisateur.

## Décision

Préparer une combinaison RBAC + ABAC : l'identité établit qui est connecté ;
les permissions contrôlent les scopes ; la policy évalue l'action et son
contexte ; le risk engine impose confirmation ou humain.

## Conséquences

Un token valide ne donne jamais accès à toutes les capacités. Les décisions
critiques doivent être versionnées et auditées.
