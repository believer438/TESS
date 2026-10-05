# T.E.S.S. applications

Les applications restent séparées du Core et communiquent uniquement avec
l’API Gateway T.E.S.S. L’application web autonome est maintenue dans
`D:/admin/MES PROJETS/TESS/apps/apps/tess_web_app`.

Elle ne contient aucune logique métier d’agent : ses responsabilités sont
l’interface utilisateur, le contexte d’écran et l’appel des contrats API.
