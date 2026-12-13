# Spec — Filtres actifs en source TMDB (onglet Anime) (2026-12-13)

## Contexte / problème
En source TMDB (listes « TMDB · … » de l'onglet Anime), `_update_source_ui()` grise **tous**
les filtres et `reload()` n'envoie que le preset de la liste (`_tmdb_request()`) : aucun filtre
UI n'est appliqué. Signalé par l'utilisateur : « les filtres ne fonctionnent pas sur les listes
anime TMDB ».

Faits mesurés en live contre le daemon patché (0003+0004), probe `probe_filters_tmdb.py` /
`probe_genres_tmdb.py` (logs `C:\Users\hz230\.vibe\tmp\`) — whitelist `discoverSupportedParams` :
- année `date.gte/lte` (YYYY → plage auto côté daemon) : 4444 → 144 (2019), `date.gte=2019` seul → 1509 ✅
- note `vote_average.gte=8` → 713 ✅
- tri `sort_by` whitelisté (popularity/vote_average/vote_count/release_date/title, `release_date.*` mappé vers `first_air_date.*` shows / `primary_release_date.*` movies) ✅
- pays `with_origin_country=JP` → 4337 ✅ ; langue `with_original_language=ja` → 4347 ✅
- genres `with_genres`/`without_genres` ✅ mais sémantique TMDB : base anime = `with_genres=16` **AND** `with_keywords=210024` ; `with_genres=16,28` (AND) → **0** résultats (keyword restrictif), `16|28` (OR) → 4444. Conclusion : mode « exclure » → `without_genres` (sûr) ; mode « inclure » → `with_genres=16,<ids…>` (AND, très restrictif — tooltip explicite).
- recherche texte : `/api/shows/search?q=` existe mais **conflit avec `/api/shows/:tmdbId` → 400** (mesuré) → **hors scope** (patch daemon 0005 + build CI ultérieur). La recherche texte reste grisée en TMDB avec un tooltip.

Option validée par l'utilisateur : **option 1** — activer en TMDB tous les filtres mesurés
(genre, année, note, tri, pays, langue), recherche texte grisée, **aucun nouveau patch daemon**.

## Hors scope (restent grisés en TMDB, aucun équivalent discover)
format (le kind shows/movies est choisi par la liste), statut, source, tag, durée, épisodes,
adulte, recherche texte.

## Design

### 1. Quels contrôles sont actifs selon la source (`_update_source_ui`)
- **Actifs en TMDB** : `year_filter`, `rating_filter`, `sort_filter`, `genre_mode`, `genre_list`,
  `country_filter`, `language_filter` (nouveau, voir §4), `filters_btn`, `advanced_btn`.
- **Grisés en TMDB** : `search_edit` (tooltip « recherche indisponible en source TMDB »),
  `format_filter`, `status_filter`, `source_filter`, `tag_filter`, `duration_filter`,
  `episodes_filter`, `adult_check`.
- **En AniList** : tout actif (comportement actuel inchangé).
- Implémentation : remplacer `_anilist_filter_widgets()` par deux listes
  `_tmdb_on_widgets()` / `_tmdb_off_widgets()` ; `_update_source_ui()` active/désactive selon
  `self._current_list()[1]`.

### 2. Mapping filtres UI → params discover (`_tmdb_collect_filters() -> dict`)
| Filtre UI | Param daemon |
|---|---|
| année `("year", y)` | `date.gte=y`, `date.lte=y` |
| année `("range", a, b)` | `date.gte=a` (si a>0), `date.lte=b` |
| année `("range", 0, 1990)` | `date.lte=1990` seul |
| note `8.0` | `vote_average.gte=8` |
| tri (combo TMDB, data = sort_by) | `sort_by=<data>` |
| genre mode **in**, ids cochés `[28, 35]` | `with_genres="16,28,35"` (AND avec le 16 de base) |
| genre mode **not**, ids cochés | `without_genres="28,35"` (le `with_genres=16` du preset reste) |
| pays `JP` | `with_origin_country=JP` |
| langue `ja` | `with_original_language=ja` |

Dans `reload()` source TMDB :
`params = anime_tmdb_params(**preset["params"])` puis `params.update(self._tmdb_collect_filters())`
(les filtres UI priment sur le `sort_by` du preset ; `air_date.*`/`vote_count.gte` du preset
« sorties récentes » restent). La pagination `_tmdb_page(kind, params, page)` est inchangée —
les filtres sont dans `params` à chaque page.

### 3. Genres TMDB (ids, pas noms AniList)
- En source TMDB, `genre_list` est peuplé depuis `client.genres(kind)` (`/api/{kind}/genres`,
  localisés via `lang`) : item texte = nom, `UserRole` data = **id TMDB**.
- En source AniList, peuplé depuis `genre_collection()` comme aujourd'hui (noms AniList).
- Au switch de source, la sélection de genres n'est pas transposable (noms différents) :
  la liste est repeuplée et les coches perdues (documenté, acceptable).
- `genre_mode` (in/not) partagé ; en TMDB le mode « in » a un tooltip « AND avec Animation +
  mot-clé anime : très restrictif ».

### 4. Combo tri selon la source
- `SORTS_TMDB` (nouvelle liste) : `popularity.desc`, `vote_average.desc`, `vote_count.desc`
  (clé i18n `anime.sort.votes`), `release_date.desc`, `title.asc`.
- Au switch de source, `sort_filter` est repeuplé (SORTS AniList ↔ SORTS_TMDB) ; la sélection
  courante est réappliquée si la clé existe des deux côtés, sinon index 0.
- TRENDING et EPISODES (AniList) n'ont pas d'équivalent discover → absents de SORTS_TMDB.

### 5. Nouvelle combo langue (volet avancé)
`language_filter` : « Toutes » (None) / « Japonais » (`ja`) → `with_original_language`.
Active en TMDB uniquement (grisée en AniList — AniList filtre déjà par pays/origine).
Clés i18n : `anime.filter.language`, `anime.filter.language.all`, `anime.filter.language.ja`.

### 6. Chips actives (`_update_chips`)
En source TMDB, les chips reflètent aussi les filtres TMDB actifs (année, note, tri non-défaut,
genres cochés, pays, langue) — même comportement qu'en AniList aujourd'hui.

### 7. i18n (fr + en, parité testée par `test_i18n.py`)
Nouvelles clés : `anime.sort.votes`, `anime.filter.language`, `anime.filter.language.all`,
`anime.filter.language.ja`, `anime.tmdb.search.unavailable` (tooltip recherche grisée),
`anime.tmdb.genre.in.tooltip` (mode in restrictif).

## Tests (`tests/test_ui_anime_tab.py`, pattern existant avec stub)
- source TMDB → `_tmdb_on_widgets()` activés, `_tmdb_off_widgets()` grisés ; retour AniList → tout actif.
- `_tmdb_collect_filters()` : chaque mapping du tableau §2 (year/range/before1990, note, tri,
  genre in → `with_genres="16,28,35"`, genre not → `without_genres`, pays, langue).
- `reload()` en TMDB appelle `discover_page` avec `anime_tmdb_params(preset)` + filtres UI fusionnés
  (sort_by du filtre prime sur celui du preset).
- `genre_list` peuplé depuis `client.genres(kind)` en TMDB (ids en UserRole).
- combo tri repeuplée selon la source.
- i18n parité fr/en (test_i18n existant couvre les nouvelles clés).

## Captures
`scripts/capture_screenshots.py` : la vue `07j-anime-tmdb.png` est régénérée avec les filtres
TMDB **actifs** (le stub HTTP répond à `/api/shows/genres` et `/api/discover/params`). Commit des PNG.

## Critères d'acceptation
1. En liste TMDB, année/note/tri/genre/pays/langue filtrent réellement la liste (vérifié en live
   contre le daemon patché local + tests stub).
2. Recherche + format/statut/source/tag/durée/épisodes/adulte restent grisés en TMDB.
3. Retour en AniList : tout redevient actif, aucun filtre TMDB ne fuite dans la requête GraphQL.
4. Tests verts (background chunkés), captures à jour, rebuild exe TOUT EST VERT.
