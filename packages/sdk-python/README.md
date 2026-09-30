# TESS Python SDK

Client minimal sans dépendance externe pour `/api/v1/chat`, `/tools` et OAuth
PKCE. Le transport est injectable pour les tests et les environnements
enterprise. Les tokens sont uniquement transmis dans le header Bearer ; le SDK
ne les journalise pas et ne contacte aucun fournisseur directement.
