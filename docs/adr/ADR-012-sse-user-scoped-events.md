# ADR-012 — Événements SSE explicitement limités à l'utilisateur

## Statut

Accepté.

## Contexte

La console TESS reçoit les mises à jour de missions, tâches, rappels et
notifications via `GET /api/v1/events/stream`. Un flux partagé ne doit jamais
exposer l'activité d'un autre utilisateur.

## Décision

Les événements livrables au navigateur appartiennent à une liste explicite et
portent `payload.user_id`. Le routeur SSE compare cette valeur à l'identité
authentifiée avant de placer l'événement dans la file de connexion. Un
événement sans `user_id`, ou d'un type non autorisé, est rejeté.

`MissionSystem` ajoute `user_id` aux événements de mission et de tâche. Il
s'agit d'un champ additif : les consommateurs existants qui ignorent les champs
inconnus restent compatibles. Les événements internes continuent d'être
publiés sur le bus mais ne sont pas diffusés au navigateur.

## Conséquences

- Les pages Tâches et Notifications peuvent se rafraîchir après un événement
  sans polling agressif.
- La lecture REST reste la source de vérité après perte ou débordement du flux.
- Tout nouveau type SSE doit être ajouté explicitement au registre autorisé et
  doit définir sa portée utilisateur dans son contrat et ses tests.

## Vérification

- `tests/python/test_event_stream.py` vérifie la portée et le rejet des
  événements sans identité.
- Le test live local crée une mission et reçoit `MISSION_CREATED` uniquement
  avec `payload.user_id` correspondant à l'utilisateur courant.
