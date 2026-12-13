# Design — Source TMDB pour l'onglet Animés (2026-12-13)

> Option **A1** validée avec l'utilisateur le 2026-12-13 : entrées TMDB préfixées
> « TMDB · … » dans la combo de listes de l'onglet Animés, **jamais mélangées** à une
> liste AniList (une entrée = une source unique). AniList reste la source par défaut,
> inchangé. Tri strict par date de dernier épisode (option B) exclu.

## Contexte et faits mesurés (API TMDB v3 en direct + daemon patché local, 2026-12-13)

- `keyword/210024` = « anime » (confirmé live).
- `discover/tv?with_genres=16&with_keywords=210024` → **4444 séries, 100 % `original_language=ja`**
  (Doraemon, Pokémon, Détective Conan, Bleach, Frieren, Jujutsu Kaisen…). Genre 16 seul →
  15843 résultats pollués (Simpsons, South Park… en tête) : **le keyword est indispensable**.
- `discover/movie?with_genres=16&with_keywords=210024` → 2394 films d'animation japonais.
- `sort_by=last_air_date.desc` est **ignoré par TMDB** (ordre strictement identique à
  `popularity.desc`, vérifié id par id) ; `last_air_date` absent des résultats discover.
- `air_date.gte/lte` (date du **dernier épisode diffusé**) fonctionne :
  `air_date.gte=2026-12-06&air_date.lte=2026-12-13` + combo anime → **91 animes** avec un
  épisode cette semaine ; 30 j + `vote_count.gte=5` → 58.
- `/tv/airing_today` → 303/jour dont 3 avec genre 16 : mauvaise source seule.
- Daemon patché actuel (curl local) : `with_keywords`, `air_date.*`, `sort_by=last_air_date.*`
  **silencieusement ignorés** ; `with_original_language=ja` déjà supporté.

## Objectif

Listes d'animés **complètes et à jour** (certains animes manquent sur AniList), dont une
liste « sorties récentes » (épisode récent en premier de pertinence), en complément — pas en
remplacement — d'AniList.

## Design retenu

### 1. Patch daemon `patches/elementum/0004-api-discover-keywords-airdate.patch`

Étend `discoverParams` (patch 0003) :

- `with_keywords`, `without_keywords` (movies **et** shows), validation `^[\d|,]+$`
  (TMDB : virgule = AND, pipe = OR) — jamais forwardé brut otherwise.
- `air_date.gte`, `air_date.lte` (**shows uniquement**), validation `^\d{4}-\d{2}-\d{2}$`,
  forwardés tels quels vers TMDB (`air_date.gte/lte` = last_air_date).
- `date.gte/lte` accepte désormais une **année (YYYY)** ou une **date (YYYY-MM-DD)** ;
  YYYY reste expandsé en `*-01-01` / `*-12-31` (rétrocompatible), YYYY-MM-DD forwardé tel quel.
- `sort_by` : aucun ajout (`last_air_date.*` est ignoré par TMDB — ne pas le whitelister pour
  ne pas mentir ; `release_date.*` couvre déjà `first_air_date.*` côté shows).
- Tests Go dans le patch (`discover_test.go`) : mapping keywords, air_date, date YYYY-MM-DD,
  rejet des valeurs invalides (400 avant tout appel upstream), avec/sans keyword.

Contraintes : `vendor/elementum` jamais modifié ; patch appliqué en CI par
`git apply --directory=vendor/elementum` ; build **100 % CI** (jamais en local) ;
après merge : `scripts/ensure_daemon.py` re-pull l'artefact, vérif curl
(`with_keywords=210024` change bien les résultats vs sans).

### 2. Client Python (`pitare/daemon/client.py`)

Aucun changement d'interface : `discover_page(kind, params, page, limit)` forward déjà
n'importe quel param. Ajout d'un helper dans `anime.py` :
`anime_tmdb_params(air_days=None, sort="popularity.desc", min_votes=0)` → dict
(`with_genres="16"`, `with_keywords="210024"`, `air_date.gte/lte` si `air_days`,
`vote_count.gte` si `min_votes`, `sort_by`).

### 3. UI onglet Animés (`pitare/ui/anime_tab.py`) — variante A1

- `LISTS` devient `(clé_i18n, source, params)` : source `"anilist"` (4 entrées actuelles,
  inchangées) ou `"tmdb"`. Nouvelles entrées TMDB (labels fr/en préfixés « TMDB · ») :
  - `anime.list.tmdb_recent` = « TMDB · Sorties récentes » → shows, `air_days=30`,
    `min_votes=5`, `sort=popularity.desc`
  - `anime.list.tmdb_popular` = « TMDB · Populaires » → shows, `sort=popularity.desc`
  - `anime.list.tmdb_top` = « TMDB · Mieux notés » → shows, `sort=vote_average.desc`, `min_votes=100`
  - `anime.list.tmdb_movies` = « TMDB · Films d'animation » → **movies**, `sort=popularity.desc`
- En source TMDB : la barre de filtres AniList (recherche texte, format, statut, source,
  pays, genres AniList, tri, note, année, tag, durée) est **grisée** (les filtres AniList
  n'ont pas de sens sur discover TMDB ; la recherche texte TMDB reste dispo dans l'onglet
  Recherche global). Seuls la combo de listes et le chargement paginé restent actifs.
- Chargement : `client.discover_page("shows"|"movies", params, page, PAGE_SIZE)` ;
  pagination incrémentale par `page` comme AniList.
- Cards : item TMDB → card comme dans `catalogue.py` (`compose_card`/`card_meta`) ;
  ouverture de la fiche détail **TMDB standard** via `open_media` avec un `TorrentResult`
  construit depuis l'item (tmdb_id, titre, année, poster, kind show/movie) → la recherche
  de torrents par épisode (multi-query `build_episode_queries`) fonctionne nativement.
- Daemon non patché (404 sur discover) : entrées TMDB grisées + tooltip « daemon à
  mettre à jour », fallback silencieux (mécanisme `_discover_available` de `catalogue.py`).
- i18n : nouvelles clés fr **et** en, parité testée (`tests/test_i18n*.py`).

### 4. Tests

- Python : construction des params TMDB par liste ; filtres grisés en source TMDB et actifs
  en AniList ; fallback 404 → entrées TMDB indisponibles ; conversion item TMDB → card/fiche ;
  parité i18n fr/en.
- Go (dans le patch) : voir §1.
- Captures `scripts/capture_screenshots.py` (offscreen) après modif UI, commit des PNG.
- Rebuild exe local (`scripts/rebuild_all.py`) après merge du nouveau daemon CI.

## Hors scope

Tri strict par `last_air_date` (option B, ~N appels `/tv/{id}`/page) ; nouvel onglet ;
toute modification d'AniList ; mélange des sources dans une même liste ; `with_keywords`
côté recherche texte (reste l'onglet Recherche TMDB existant).

## Vérification

1. `git apply --check --directory=vendor/elementum patches/elementum/0004-*.patch` + tests Go CI.
2. Après re-pull daemon : curl `shows/discover?with_genres=16&with_keywords=210024&air_date.gte=<today-30>&limit=5`
   → résultats différents de `with_genres=16` seul, 100 % ja.
3. pytest (chunkés background) + captures + rebuild exe → « TOUT EST VERT ».
