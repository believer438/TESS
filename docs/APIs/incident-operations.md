# API des incidents et exploitation

Les dossiers sont persistants et isolés par `user_id`. Le chat peut créer ou
enrichir un dossier, mais ne confirme jamais une transmission externe sans
résultat vérifiable.

## Cycle

- `GET /api/v1/cases` : dossiers de l'utilisateur authentifié.
- `GET /api/v1/cases/{case_id}` : lecture propriétaire.
- `POST /api/v1/cases/{case_id}/events` : ajoute un événement auditable.
- `POST /api/v1/cases/{case_id}/assign` : affecte un responsable/service.
- `POST /api/v1/cases/{case_id}/escalate` : escalade avec motif.
- `POST /api/v1/cases/{case_id}/acknowledge` : enregistre un accusé de réception.
- `POST /api/v1/cases/{case_id}/resolve` : clôture avec résumé ; les conditions
  de résolution exigent `verified: true`.
- `POST /api/v1/cases/{case_id}/reopen` : rouvre un dossier résolu.

Les mutations acceptent `idempotency_key` dans le corps. Une même clé ne crée
pas un second événement. Un `dedupe_key` explicite rapproche uniquement les
dossiers ouverts du même utilisateur ; deux incidents sans cette clé restent
distincts.

## File opérateur

`GET /api/v1/cases/operations/queue` exige un rôle ou une permission opérateur
et retourne les dossiers ouverts, priorités, affectations, escalades, échecs et
communications sans accusé. Il ne rend pas cette route accessible à un invité.

## Intervention externe

Les connecteurs du fichier `connectors/registry.json` sont actuellement en
mode `MOCK`. TESS peut préparer un dossier ou déclarer une capacité indisponible,
mais ne doit pas dire qu'un appel, SMS, service de secours ou autorité a été
contacté tant qu'un transport HTTPS configuré n'a pas retourné une référence de
livraison vérifiable.
