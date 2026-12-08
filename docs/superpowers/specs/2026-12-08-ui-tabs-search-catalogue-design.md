# Design — Onglets Recherche & Catalogue (2026-12-08)

## Contexte et décisions actées (brainstorming)

- **Onglet Recherche** : recherche TMDB (`/api/search`) dans un champ dédié à l'onglet,
  table de résultats médias à gauche, panneau détail à droite. Au clic sur un média :
  film → liste des streams ; série → saisons → épisodes → streams (même drill-down que le Catalogue).
  La top bar perd son champ de recherche.
- **Onglet Catalogue** : point d'entrée = listes TMDB officielles
  (`/api/movies/lists/{list}`, `/api/shows/lists/{list}` : popular, top_rated, now_playing, on_the_air…),
  grille de cartes à gauche, panneau détail à droite.
- **Navigation** : deux panneaux (liste/grille à gauche, détail à droite) dans les deux onglets.
  Le panneau droit a une pile de navigation interne avec bouton « Retour » :
  fiche média → (série) liste des saisons → liste des épisodes → streams.
- Fait constaté : l'API JSON du daemon n'a **pas** de recherche brute de torrents côté providers
  (vérifié dans `api/json/openapi.yaml` d'elgatito/elementum master) ; la recherche reste TMDB → streams.

## Architecture

- `pitare/ui/search_tab.py` (nouveau) : `SearchTab(QWidget)` — champ recherche + table résultats (gauche) + `MediaDetailPanel` (droite).
- `pitare/ui/catalogue.py` (rework) : `CatalogueTab(QWidget)` — sélecteur de liste TMDB + grille de cartes (gauche) + `MediaDetailPanel` (droite).
- `pitare/ui/media_detail_panel.py` (nouveau) : `MediaDetailPanel(QWidget)` partagé, pile de navigation
  (media / saisons / épisodes / streams), signaux `play_requested(object)`.
- `pitare/daemon/client.py` : ajout de `show(tmdb_id)` (`GET /api/shows/{id}`) et
  `season(tmdb_id, season_number)` (`GET /api/shows/{id}/seasons/{s}`).
- `main_window.py` : le `QStackedWidget` accueille `SearchTab`, `CatalogueTab`, vues Téléchargements/Historique ;
  la lecture (play → mpv + mini-lecteur) est inchangée, branchée sur `play_requested`.

## Flux de données

- Recherche : `client.search(query)` → table → clic → panneau :
  film → `client.streams(tmdb, "movie")` ; série → `client.show(tmdb)` (saisons) →
  `client.season(tmdb, s)` (épisodes) → `client.streams(tmdb, "episode", s, e)`.
- Catalogue : `client.list("movies", "popular")` → cartes → idem ci-dessus.
- Appels longs (streams ~30 s mesuré) en QThread ; états vide / chargement / erreur avec
  bouton Réessayer (cf. `docs/DESIGN.md`) ; erreurs daemon avec message réel.

## Hors scope

- Recherche brute providers (pas d'endpoint daemon), fournisseurs tiers, thèmes, TV mode.
- Les onglets Téléchargements / Historique / Paramètres ne changent pas.

## Tests

- `tests/test_daemon_client.py` : `show()`, `season()`, `list()` avec FakeSession.
- `tests/test_ui_tabs.py` (offscreen) : navigation Recherche (résultats → streams) et
  Catalogue (cartes → fiche → saisons → épisodes → streams).
- `tests/test_design_tokens.py` reste vert ; `scripts/capture_screenshots.py` régénère les captures.
