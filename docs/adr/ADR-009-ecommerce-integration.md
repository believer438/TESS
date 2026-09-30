# ADR-009 — E-commerce autonome et sans paiement implicite

## Contexte

La recherche de produit, l'ajout au panier et l'achat n'ont pas le même
niveau de risque.

## Décision

E-commerce est un adaptateur externe indépendant. La recherche et le panier
peuvent avoir des contrats séparés ; l'achat est une action sensible qui
demande résumé, confirmation, paiement sécurisé et vérification de commande.

## Conséquences

Les mocks décrivent les états et erreurs, mais aucune fixture ne doit être
présentée comme une commande réelle.
