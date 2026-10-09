# ADR-017 — Intake de sécurité sémantique et continuité des dossiers

- **Statut** : accepté
- **Date** : 2026-10-09
- **Domaine** : sécurité conversationnelle, orchestration et dossiers

## Constat

Le chemin historique pouvait laisser une déclaration de séquestration tomber
dans la conversation générale. Le dialogue proposait alors des coordonnées
non vérifiées, redemandait si le danger était immédiat et concaténait parfois
le brouillon du dossier au nouveau message. La réponse devenait répétitive et
le modèle pouvait confondre une capacité avec une action exécutée.

## Décision

Le classifieur LLM expose un signal sémantique `potential_safety_risk` pour
les descriptions directes, indirectes, fautives ou incomplètes. Le Core
convertit ce signal en intake de sécurité prudent ; les signaux déterministes
restent une frontière de secours pour la sécurité, la validation et les
permissions, pas le mécanisme général de compréhension.

L'orchestrateur transmet le dossier actif séparément du texte courant. Une
consultation de dossier est en lecture seule et reprend son code existant. Un
suivi indépendant n'est pas absorbé par le dossier de sécurité. Une personne
qui ne connaît pas sa localisation peut l'indiquer comme indisponible ; TESS
passe à la prochaine question utile au lieu de la redemander.

L'aide conversationnelle est produite avant le suivi administratif pour un
danger potentiel. Aucun numéro, service ou intervention n'est annoncé sans
présence vérifiée dans le runtime et preuve de résultat. Si la persistance du
dossier échoue, TESS ne confirme pas son enregistrement durable et ne prétend
aucune transmission externe.

## Conséquences

- Les quatre agents métier restent inchangés et les actions passent par le
  registre d'outils et la politique d'autorisation.
- Les tests couvrent les paraphrases, les fautes, les messages successifs,
  les consultations et la défaillance du fournisseur.
- Une intégration de secours réelle reste nécessaire avant de déclarer une
  alerte externe ou une intervention effectuée.
