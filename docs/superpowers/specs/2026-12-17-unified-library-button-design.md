# Design — Bouton unique « Bibliothèque » (daemon = source de vérité)

Date : 2026-12-17
Statut : validé par l'utilisateur (« go »)

## Contexte

La page détail d'une œuvre affichait 3 boutons d'« ajout à la bibliothèque » distincts :
1. Cœur (`fav_btn`) → flag local `favorite` (JSON de l'app)
2. Bookmark (`track_btn`) → flag local `tracking` (JSON de l'app)
3. Liste (`lib_daemon_btn`) → `POST/DELETE /api/library/{kind}/{tmdb_id}` (daemon Elementum)

Objectif : **un seul bouton, une seule feature**. Le daemon Elementum devient la
source de vérité de « dans ma bibliothèque ».

## Décisions actées (avec l'utilisateur)

| Sujet | Décision |
|---|---|
| Comportement du bouton | Local + daemon synchronisés → **remplacé par : daemon seul** (approche C) |
| Daemon éteint | **Cache local read-only** de la dernière liste connue ; bouton en lecture seule |
| Sans tmdb_id (torrents bruts `local:`) | **Bouton désactivé**, tooltip explicatif |
| Sections Favoris / Suivi | **Fusionnées / supprimées** : une seule section « Ma bibliothèque » (daemon) |
| Retrait (re-clic) | `DELETE /api/library/{kind}/{id}` + mise à jour du cache |
| Icône du bouton | **Bookmark** (cohérent avec la sidebar) |
| Périmètre | **Partout** : page détail, vue Bibliothèque, badges vignettes, hero, menus contextuels |

## Design détaillé

### 1. API daemon (existant, inchangé)

- `GET /api/library/movies|shows?page=N` → liste paginée (client : `library_list(kind, page)`)
- `POST /api/library/{kind}/{tmdb_id}` → ajout (204)
- `DELETE /api/library/{kind}/{tmdb_id}` → retrait (204)

### 2. Cache daemon côté app (nouveau)

- Fichier local (à côté du JSON library existant, ex. `library_daemon_cache.json`) :
  `{ "movies": [tmdb_id...], "shows": [tmdb_id...], "fetched_at": <ts> }`
- Rafraîchi quand le daemon répond : toutes les pages de `movies` + `shows`.
- Daemon éteint → lecture du cache ; l'UI affiche un état « hors ligne, lecture seule »
  et le bouton bibliothèque est désactivé (pas d'écriture possible).
- Le cache est read-only pour l'utilisateur : jamais édité à la main.

### 3. Page détail (`media_detail_page.py`)

- Suppression de `fav_btn`, `track_btn`, `lib_daemon_btn` et des signaux
  `favorite_toggled` / `tracking_toggled` associés.
- Un seul bouton checkable `lib_btn` (icône bookmark, 36×36, `iconOnly`) :
  - coché = œuvre dans la bibliothèque (cache daemon, match par `tmdb_id`)
  - tooltip : « Ajouter à ma bibliothèque » / « Retirer de ma bibliothèque »
  - clic → `POST` ou `DELETE` daemon, puis refresh du cache + recoche/décoche
  - sans `tmdb_id` → bouton désactivé, tooltip « Nécessite une correspondance TMDB »
  - daemon éteint → bouton désactivé (cache read-only)
- Les autres boutons (retour, bande-annonce, « vu ») sont inchangés.

### 4. Vue Bibliothèque (`library_view.py`)

- Sections : **Ma bibliothèque** (daemon via cache) + En cours / Vus / Torrents bruts /
  Historique (stockage local, inchangés).
- Suppression des sections `favorites` et `tracking`.
- Menu contextuel : « Ajouter aux favoris » / « Suivre » / « Retirer des favoris » /
  « Arrêter le suivi » supprimés → une seule action « Retirer de ma bibliothèque »
  (`DELETE` daemon + cache) quand l'œuvre est dans le daemon.

### 5. Badges

- Vignettes (`thumbnails.py`) : `in_library` = match `tmdb_id` dans le cache daemon.
- Hero (`hero_banner.py` / page détail) : badge « Dans ma bibliothèque » idem.

### 6. Stockage local de l'app (`library.py`)

- Ne conserve plus que l'historique de lecture / progression / flags d'épisodes vus.
- Les flags `favorite` / `tracking` et leurs méthodes (`set_favorite`, `set_tracking`,
  `is_favorite_key`, `is_tracking`, `_set_work_flag`) sont supprimés.
- Les données existantes (JSON) restent lisibles sans erreur (clés ignorées), mais ne
  sont plus écrites.

### 7. i18n (fr + en, parité testée)

Nouvelles clés (exemples) : `detail.add_to_library`, `detail.remove_from_library`,
`detail.library_needs_tmdb`, `detail.library_offline`, `library.section.library`,
`library.ctx.remove_from_library`. Suppression des clés `favorite`/`tracking` devenues
inutiles. Parité fr/en vérifiée par le test existant.

### 8. Tests

- `media_detail_page` : un seul bouton, états coché/décoché, désactivé sans tmdb_id,
  désactivé daemon éteint, appels POST/DELETE mockés.
- `library_view` : sections attendues, menu contextuel simplifié.
- Cache daemon : écriture, lecture, fallback hors ligne.
- Badges vignettes/hero : calcul depuis le cache.
- i18n : parité fr/en.

## Hors scope

- File d'attente d'actions rejouées quand le daemon revient (approche rejetée).
- Édition manuelle du cache.
- Migration écrite des anciens flags `favorite`/`tracking` vers le daemon.
