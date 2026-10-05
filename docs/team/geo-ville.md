# Squad Geo / Ville

**Squad ID :** `SQUAD_GEO`  
**Mission :** Intelligence géographique Goma — trafic, cartes, lieux locaux, météo.

## Agents

| Agent | Rôle |
|-------|------|
| `ville-orchestrator` | **Lead** — routage intentions ville |
| `traffic-agent` | Embouteillages, incidents routiers |
| `mobility-agent` | Itinéraires, ETA |
| `mapping-agent` | Géocodage, cartographie |
| `local-knowledge-agent` | Alias locaux, POI Goma |
| `infrastructure-agent` | Infrastructures urbaines |
| `weather-agent` | Météo |

## Roadmap Phase 5

Specs planifiées : `geo-knowledge-agent`, `visual-geolocation-agent`, `place-search-agent`, `local-name-agent` (`agents/specs/`).

## Principe Geo Intelligence

Observation ≠ vérité. Confiance graduée : ville → quartier → rue → bâtiment.
# Intelligence locale de Goma

La façade `core/city/service.py` fournit un accès unique à la connaissance
locale :

- `GET /api/v1/city/places/search?q=...` pour les lieux et quartiers ;
- `GET /api/v1/city/resolve?name=...` pour les noms populaires ;
- `GET /api/v1/city/places/{id}/neighbors` pour les relations du graphe ;
- `GET /api/v1/city/snapshot` pour l'état du catalogue.

Chaque résultat expose `confidence`, `sources`, `freshness` et `retrieved_at`.
En Phase 0, `freshness=PHASE0_SEED` signifie que TESS n'affirme pas une
actualité temps réel. Les agents passent par cette façade et ne lisent pas une
intégration externe directement.

Lorsque PostgreSQL/Supabase est disponible, le bootstrap charge exclusivement
les lieux, repères et relations présents dans `geo.places`, `geo.landmarks` et
`geo.place_relations`. Une base geo vide produit un catalogue vide marqué
`SUPABASE_GEO`; le graphe `PHASE0_SEED` est réservé au mode dégradé et aux
tests. Les tables geo sont protégées par RLS et ne sont pas accessibles
directement aux rôles client.
