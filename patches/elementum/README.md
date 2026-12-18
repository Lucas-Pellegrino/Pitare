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

## 0004-api-discover-keywords-airdate.patch

**Quoi :** `with_keywords`/`without_keywords` (ids, virgule=AND, pipe=OR), dates complètes
`YYYY-MM-DD` pour `date.*` **et** `air_date.gte/lte` (shows : filtre sur `last_air_date`), et
`GET /api/discover/params` qui expose les params supportés par type de média (détection d'un
daemon ancien côté client). Dates validées par `time.Parse` (calendrier réel).

## 0005-api-discover-last-air-date-sort.patch

**Quoi :** `sort_by=last_air_date.*` whitelisté sur shows (TMDB l'ignore upstream) : pool de 100
résultats en popularité, `last_episode_to_air.air_date` (fallback `last_air_date`) lu via
`/tv/{id}`, re-tri local, page servie depuis le pool. `/api/discover/params` expose aussi les
`sort_by` whitelistés par média.

## 0006-api-discover-anime-pool.patch

**Quoi :** `anime_pool=FR,JP,...` (shows) = keyword 210024 OR (genre 16 + `with_origin_country`).
TMDB ne sait pas faire ce OR cross-param : pools upstream séparés (keyword / genre+pays),
fusion dédup par id, re-tri local, `total` = taille du pool fusionné (pager exact).

## 0007-api-discover-anime-pool-per-origin.patch

**Quoi :** un pool upstream **par origine** (`with_origin_country` à un seul code : une virgule
est lue comme AND par TMDB — mesuré 2026-12-14, `JP,FR` -> 1 résultat, ce qui évinçait les anime
FR type Dreamland de toutes les pages). Échec d'un côté -> erreur 502 (pas de pool réduit
silencieusement au côté keyword).

## 0008-api-revue-2026-12-15-build-info.patch

**Quoi (revue globale 2026-12-15) :**
- `api/json/search_torrents.go` : `writeMu sync.Mutex` autour des écritures NDJSON
  (`onResults` est appelé hors mutex par provider — lignes entrelacées / race) et
  `context.WithTimeout(c.Request.Context(), ...)` (la déconnexion HTTP annule la recherche).
- `api/json/discover.go` : dates `date.*`/`air_date.*` validées par `time.Parse("2006-01-02")`
  (la regex `^\d{4}-\d{2}-\d{2}$` acceptait 2020-13-45 — test Go rouge) ; `without_genres`
  whitelisted, ids `with_genres`/`without_genres` validés (`^[\d|,]+$`, 400 avant upstream).
- `tmdb/discover_lastair.go` : une page du pool discover en échec -> `total=-1` (502), plus de
  pool partiel présenté comme complet.
- `GET /api/build_info` (nouveau) : `{"patches_digest": ...}` embarqué via
  `//go:embed build_digest.txt` — la CI régénère ce fichier (sha256 ordonné des patches)
  avant `make`, et publie `manifest.json` à côté de l'artefact Windows. Le client compare au
  digest attendu (`pitare/_buildinfo.py`, généré par `scripts/ensure_daemon.py`) et refuse ou
  remplace un daemon déjà lancé sur le port dont le build ne correspond pas.

**Tests :** `discover_test.go` (dates bissextiles, `without_genres`, pool partiel -> 502),
`build_info_test.go`. Tournés en CI par le job `daemon-tests` (`make test` sur vendor patché).

## 0010-playback-video-extensions.patch

**Quoi (constat 2026-12-18, session de test Pitare) :** un torrent piégé contenant un
`.exe` renommé en film (« Behemoth! 2026 1080p HD h264- ETHEL.exe ») a été accepté en
lecture : session `resolving -> buffering -> ready` directe (torrent mono-fichier, auto-
sélection sur `biggestFile` sans filtre d'extension), et mpv a reçu 17 Mo de données
exécutables avant de refuser (« Failed to recognize file format », exit=2). Le daemon ne
filtrait les candidats que par **taille** (`GetCandidateFiles`, `torrent.go`), jamais par
extension, et le statut `ready` n'expose pas le nom de fichier — l'app ne peut donc pas
valider côté client.

**Fichiers touchés :**
- `bittorrent/torrent.go` : nouveau `IsVideoFileName(name)` + map `videoFileExtensions`
  (.mkv .mp4 .avi .m4v .ts .wmv .flv .webm .mpg .mpeg .mov .ogm .m2ts — aligné sur
  `VIDEO_EXT` de `pitare/media.py`) ; filtre de `candidateFiles` par extension après la
  boucle principale (avant la branche Blu-ray, qui reconstruit sa propre liste .m2ts).
  La détection RAR et le regex `skipFileRegex` sont préservés (filtre appliqué en fin de
  boucle, pas dans la boucle).
- `api/json/playback.go` : garde-fou dans `settle()` — la transition vers `ready` est
  refusée (`PlaybackStateError` + log Warningf + `p.Close()` par `run()`) si le fichier
  choisi a une extension non vidéo. Fail-open si `Path` et `Name` sont tous deux vides
  (nom indéterminable). Couvre le chemin auto-sélection (`biggestFile`) que le filtre de
  candidats ne couvre pas.

**Vérifications locales :** `gofmt -e` OK sur les deux fichiers patchés ; `git apply --check
--directory=vendor/elementum` OK sur vendor pristine. **Non compilé en local** (règle repo :
cgo + libtorrent) — la compilation de référence reste la CI (`daemon-windows` + `daemon-tests`).
Au premier run CI : vérifier que le job `daemon-tests` passe et smoke-test
`POST /api/playback` avec un magnet dont le fichier est un .exe → attendre `state=error`.

## 0011-resume-prebuffer.patch

**Quoi (constat 2026-12-18) :** sur Behemoth FLUX à 28,3 %, la reprise demandait la
pièce 331 hors du prébuffer initial. Les attentes daemon mesurées incluaient la pièce
335 pendant 9,800139 s ; pendant cette attente, les captures `window` sont restées
strictement identiques pendant 6,593 s tandis que `time-pos` avançait puis se figeait.
Le prébuffer upstream commençait toujours à l'offset 0 : la reprise pouvait donc
démarrer hors de la zone prioritaire. Ce patch transmet la position de reprise au
daemon et prébufferise autour de la cible, sans prétendre supprimer une famine réseau.

**Contrat API :**
- `start_percent` optionnel, nombre dans `[0,100]` ; absent ou `0` = comportement
  historique (`off=0`, `length=startBufferSize`) ; hors bornes = HTTP 400.
- Le même pourcentage est résolu une seule fois côté application, envoyé au daemon et
  utilisé par mpv. Pour une reprise supportée, mpv démarre en pause et l'application
  attend au moins 30 s de cache sans underrun (timeout 120 s). VLC et la lecture à 0 %
  conservent leur comportement.

**Range de prébuffer :** dans `bittorrent/prebuffer.go`, le helper pur calcule
`target = clamp(floor(file.Size * start_percent / 100), 0, file.Size)`,
`pre_roll = min(startBufferSize, max(4 * pieceLength, floor(file.Size / 100)))`,
`off = max(0, target - pre_roll)` et
`length = min(startBufferSize + pre_roll, file.Size - off)`.
`Torrent.Buffer` reste un wrapper compatible appelant `BufferAt(..., nil)` ; Up Next
conserve donc l'ancien comportement. Les offsets réellement observés à 24,8 % et
28,3 % sont couverts par les tests.

**Compromis :** la plage initiale peut atteindre `startBufferSize + pre_roll`, soit
jusqu'à 2× le buffer demandé, bornée par la taille du fichier ; la gestion mémoire
existante peut l'ajuster. C'est un prébuffer ciblé, pas une garantie de disponibilité
des pièces ni une correction des seeds/du réseau.

**Fichiers touchés :**
- `api/json/api.gen.go`, `api/json/openapi.yaml` : binding et schéma `start_percent`.
- `api/json/playback.go` : validation avant les autres contrôles et propagation dans
  `bittorrent.PlayerParams`.
- `api/json/playback_test.go` : validation et binding JSON (à exécuter en CI).
- `bittorrent/player.go` : `StartPercent` et appel initial `BufferAt`.
- `bittorrent/prebuffer.go`, `bittorrent/prebuffer_test.go` : helper pur et tests des
  défauts, des reprises 24,8/28,3/100 %, du clamp et des offsets observés.
- `bittorrent/torrent.go` : wrapper `Buffer`, nouveau `BufferAt` et utilisation du range.

**Vérifications locales :**
- Helper pur seul, en file-list sans imports Elementum/cgo : rouge puis vert
  (`resume-go-red.log`, `resume-go-green-after-typefix.log`) ; même test vert sur la
  copie après application cumulative (`resume-apply-check-final.log`).
- Application réelle cumulative 0001→0011 sur une seconde copie pristine, marqueurs
  `StartPercent`/`BufferAt` présents, `git status --porcelain vendor/elementum` vide.
  Le patch est en LF, conformément à `.gitattributes` (`*.patch text eol=lf`).
- Reproduction minimale du typage Go rouge puis verte après correction du retour de
  `validateStartPercent` en `*failure` (`resume-type-red.log`, `resume-type-green.log`).
- Python : `py_compile` et `git diff --check` OK ; gates focalisés
  `resume-focused-a.log` = 184 passed, `resume-focused-b.log` = 42 passed, 4 skipped
  (226 passed, 4 skipped au total). Warnings Qt/deprecation préexistants.

**Limites :** aucun `go test` des packages Elementum, aucun build du daemon et aucun
test d'intégration Go n'ont tourné localement (règle cgo/libtorrent du repo). Les jobs
CI `daemon-tests` et `daemon-windows` doivent passer, puis une preuve live reste
nécessaire pour valider le prébuffer, la pause mpv et les frames après déblocage.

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
2. CI : job `daemon-tests` applique les patches et lance `make test` (go test, image
   linux-x64) ; `daemon-windows` build ensuite depuis `vendor/elementum/`.
3. Smoke test sur le daemon buildé :
   `curl "http://127.0.0.1:65220/api/search/torrents?query=ubuntu"` → 200 + JSON
   (404 = daemon non patché).

## Récupérer le daemon patché (run CI manuel, sans release)

Workflow `build-packages.yml` a un trigger `workflow_dispatch` :
GitHub → Actions → build-packages → **Run workflow** sur `main` → job
`daemon-windows` → artefact `elementum-windows-x64` → remplacer
`%APPDATA%\pitare\bin\elementum.exe` (dev) ou `build\bin\elementum.exe`
(avant rebuild de l'exe).
