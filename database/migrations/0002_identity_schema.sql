-- DEPRECATED — ne pas appliquer sur les nouveaux déploiements.
--
-- Ce fichier SQL legacy (clés TEXT, schéma pré-ORM) est remplacé par :
--   migrations/versions/001_initial_schemas.py  (Alembic)
-- qui crée le schéma ``identity`` depuis les modèles ORM :
--   core/database/models/identity/
--
-- Conserver ce fichier comme référence historique uniquement.

-- NO-OP (schéma géré par Alembic 001)
SELECT 1;
