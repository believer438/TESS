# Architecture offline-first

```text
Local state → Outbox → Server → Acknowledgement → Inbox/Sync
```

Les opérations locales ont un identifiant unique et un état `PENDING`. La
reconnexion déclenche la synchronisation, mais ne transforme pas une demande
en succès sans accusé serveur.

Stratégies prévues :

- préférences non critiques : client wins ;
- données de référence : server wins ;
- événements append-only : merge par identifiant ;
- mission ou permission : conflit explicite puis revue humaine ;
- action financière : jamais de résolution silencieuse.
