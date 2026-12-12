# Patches Elementum (daemon) — modèle « vendor pristine + patch au build »

Pitare ne modifie **jamais** le repo upstream `elgatito/elementum`.

- `vendor/elementum/` = sources upstream **pristines** au SHA épinglé
  (provenance : `vendor/elementum/UPSTREAM.txt`). Ne JAMAIS éditer à la main.
- `patches/elementum/*.patch` = **notre delta**, unique source de vérité.
  Appliqué au moment du build par la CI (job `daemon-windows` :
  `git apply patches/elementum/*.patch` dans `vendor/elementum/` avant `make`).
  Ordre d'application : alphabétique. Un conflit = build en échec (fail-fast).

## 0001-api-search-torrents.patch

**Quoi :** ajoute `GET /api/search/torrents?query=...` à l'API JSON du daemon
(recherche brute texte libre sur les providers configurés, via le builtin Burst —
fonctionne sans Kodi). Cache sous `xxhash(query)`, partagé avec la route Kodi `/search`.

**Fichiers touchés :**
- `api/json/search_torrents.go` (nouveau) : handler `SearchTorrents`
- `api/json/server.go` : `group.GET("/search/torrents", Server{}.SearchTorrents)`
  dans `Register()`, après `RegisterHandlersWithOptions`

**Pourquoi :** la route legacy `/search?q=` est gatee sur un host Kodi
(`if xbmcHost == nil { return }` dans `api/search.go`), inutilisable headless.
La mécanique interne (`providers.Search` → Burst) marche sans Kodi.

**Évolution 2026-12-09 :** le handler streame aussi les **résultats partiels** —
un event NDJSON `{"type":"streams","streams":[...]}` par provider dès qu'il répond,
avant l'event final `{"type":"results",...}`. Le client affiche ainsi les streams
au fur et à mesure au lieu d'attendre tous les providers.

## 0002-burst-partial-results.patch

**Quoi :** ajoute un 4e paramètre `onResults func(new []Result)` à
`burst.Search` (`providers/burst/search.go`), appelé avec les résultats frais de
chaque provider dès qu'il répond (hors mutex, `results` est local au goroutine).
Le seul autre appel upstream, `providers/builtin.go`, passe `nil` (comportement
inchangé). Utilisé par le handler `SearchTorrents` du patch 0001.

**Fichiers touchés :**
- `providers/burst/search.go` : signature + appel `onResults` dans la goroutine provider
- `providers/builtin.go` : appel existant complété avec `nil`

## 0003-api-discover.patch

**Quoi :** expose `GET /api/movies/discover` et `GET /api/shows/discover` — le TMDB discover en
filtrage serveur : multi-genres `with_genres` (virgule = AND, pipe = OR), plage d'années
`date.gte`/`date.lte` (une année, étendue en `<champ date>.gte/.lte`), langue d'origine
`with_original_language`, pays `with_origin_country`, casting `with_cast` (films uniquement),
note min `vote_average.gte`, votes min `vote_count.gte`, tri `sort_by` whitelisté
(`popularity`/`vote_average`/`vote_count`/`release_date`/`title` en asc/desc, repli
`popularity.desc` si inconnu), plus `page`/`limit`/`lang`. Réponse : `MediaItemPage` annotée
(watched/library/progress), comme les listes du catalogue.

**Fichiers touchés :**

- `api/json/discover.go` (nouveau) : `discoverParams` (mapping query → `napping.Params`, cf.
  `api/advanced_search.go advancedSearchParams`) et les handlers `DiscoverMovies`/`DiscoverShows`
  qui appellent `tmdb.DiscoverMovies`/`tmdb.DiscoverShows(..., tmdb.Lite)` puis répondent
  `mediaPage(annotate(...))`. Validation avant tout appel upstream : `page`/`limit`/`lang` via
  `args` (400), année `date.gte/lte` bornée 1870-2100 (400), page au-delà des 500 pages servies
  par TMDB → page vide sans appel. TMDB en échec → 502 `internal_error`.
- `api/json/server.go` : `group.GET("/movies/discover", Server{}.DiscoverMovies)` et
  `group.GET("/shows/discover", Server{}.DiscoverShows)` dans `Register()`, juste après la route
  `/search/torrents` du patch 0001. Hors spec OpenAPI générée, comme 0001 ; pas de conflit de
  route (`/movies/genres` coexiste déjà avec `/movies/:tmdb_id`).
- `api/json/discover_test.go` (nouveau) : tests unitaires de `discoverParams` (genres, années,
  whitelist des tris, `with_cast` films-only) et tests de handlers avec TMDB stubbé (200 +
  params transmis upstream, 400 avant tout appel upstream, 502 si TMDB down).

**Pourquoi :** les filtres riches du catalogue (multi-genres, plage d'années, tri serveur, note
min) n'existent côté serveur que via discover ; `by_genre` ne accepte qu'un seul genre et une
seule année. Le filtrage serveur évite aussi de charger des pages entières pour les filtrer côté
client.

**Fallback client :** le patch n'est présent que dans les daemons buildés après ce commit. Le
client Python appelle `/api/{movies|shows}/discover` et retombe sur `list_page("by_genre")` +
filtres client-side quand le daemon répond 404 (`DaemonError.status == 404`).

## Suivre les mises à jour upstream (procédure)

```bash
SHA=<nouveau_sha_upstream>
# 1. Télécharger les sources pristine du nouveau SHA
curl -L "https://github.com/elgatito/elementum/archive/$SHA.tar.gz" -o /tmp/e.tar.gz
rm -rf /tmp/elementum-new && mkdir -p /tmp/elementum-new
tar -xzf /tmp/e.tar.gz -C /tmp/elementum-new --strip-components=1

# 2. Vérifier que nos patches passent encore sur ce SHA
cd /tmp/elementum-new
for p in /c/Users/hz230/dev/Pitare/patches/elementum/*.patch; do
  git apply --check "$p" || { echo "CONFLIT: $p"; exit 1; }
done

# 3. Remplacer l'arbre vendoré et mettre à jour la provenance
cd /c/Users/hz230/dev/Pitare
rm -rf vendor/elementum && cp -r /tmp/elementum-new vendor/elementum
printf 'upstream: https://github.com/elgatito/elementum\nsha: %s\ndate: %s\nATTENTION: arbre PRISTINE — patches appliques au build par la CI.\n' "$SHA" "$(date +%F)" > vendor/elementum/UPSTREAM.txt
```

Si un patch entre en conflit au step 2 : résoudre dans `/tmp/elementum-new`
à la main, puis régénérer le fichier `.patch` :

```bash
git clone --depth 1 https://github.com/elgatito/elementum /tmp/e && cd /tmp/e
git fetch --depth 1 origin $SHA && git checkout $SHA
# ... refaire les modifs ...
git add -A && git diff --cached > /c/Users/hz230/dev/Pitare/patches/elementum/0001-....patch
```

## Vérifications après chaque changement

1. `git apply --check` de tous les patches sur l'arbre `vendor/elementum/` (exit 0).
2. CI : job `daemon-windows` applique les patches puis build depuis `vendor/elementum/`.
3. Smoke test sur le daemon buildé :
   `curl "http://127.0.0.1:65220/api/search/torrents?query=ubuntu"` → 200 + JSON
   (404 = daemon non patché).

## Récupérer le daemon patché (run CI manuel, sans release)

Workflow `build-packages.yml` a un trigger `workflow_dispatch` :
GitHub → Actions → build-packages → **Run workflow** sur `main` → job
`daemon-windows` → artefact `elementum-windows-x64` → remplacer
`%APPDATA%\pitare\bin\elementum.exe` (dev) ou `build\bin\elementum.exe`
(avant rebuild de l'exe).
