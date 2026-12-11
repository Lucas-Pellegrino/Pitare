# Filtres fluides/pertinents dans tous les onglets — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **NOTE session :** exécution **inline** (décision utilisateur), un commit par tâche, tests verts avant chaque commit, captures offscreen revues après chaque tâche UI.

**Goal:** Rendre les filtres de tous les onglets (Catalogue Films/Séries, Anime, Recherche, fiche streams) fluides, cohérents et pertinents : plus aucun filtre cassant ou ignoré silencieusement, filtrage côté serveur quand l'API le permet (TMDB discover via patch daemon, AniList browse), sinon filtrage client-side fiable sur des pages larges avec auto-chargement, et un modèle unique « la liste = la source, les filtres filtrent ».

**Architecture:** (1) couche client `pitare/daemon/client.py` enrichie (méthodes "page" qui conservent `total_pages`/`total_results`, méthode `discover_page` avec fallback 404) ; (2) un patch daemon `patches/elementum/0003-api-discover.patch` qui expose `GET /api/{movies|shows}/discover` en réutilisant `tmdb.DiscoverMovies/DiscoverShows` + le mapping de `advancedSearchParams` ; (3) `pitare/anime.py` étendu (filtres AniList `genre_in`/`startDate_*`/… + `PageInfo.hasMore`) ; (4) UI : correction des bugs P0 d'abord, puis filtres avancés par onglet. Le client détecte un daemon sans l'endpoint discover (404) et retombe sur le comportement actuel — aucun daemon cassé.

**Tech Stack:** Python 3.12 (`py -3.12`), PySide6 (Qt offscreen pour tests/captures), pytest, requests, Go (dispo en local : `/c/Program Files/Go/bin/go`) pour valider le patch daemon. Contrat daemon : `vendor/elementum/api/json/openapi.yaml` (lecture seule ; les modifs daemon passent par `patches/elementum/*.patch`, appliqués au build par la CI `build-packages.yml` jobs `daemon-*`).

**Règles AGENTS.md actives :** plan avant code ; tests verts avant chaque commit ; un commit par sujet ; reproduire avant corriger ; fichiers CRLF (écrire via script python UTF-8 si l'outil gère mal les accents) ; i18n fr+en pour toute nouvelle chaîne UI ; après toute modif de `pitare/ui/**` lancer `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` et review les captures ; pytest et captures **uniquement en background** (`tools.process.start`, logs dans `C:\Users\hz230\.vibe\tmp\*.log`) — en foreground le process est tué à ~65 % ; ne jamais tuer de process python globalement ; app↔daemon 127.0.0.1 uniquement ; `vendor/elementum/` jamais édité à la main (patchs uniquement).

---

## 1. État des lieux des filtres (vérifié dans le code, avec références)

### 1.1 Onglet Catalogue Films/Séries — `pitare/ui/catalogue.py`

| # | Problème | Preuve |
|---|----------|--------|
| C1 | **Le filtre Qualité vide toute la grille.** Les items du catalogue sont des medias TMDB : `_media_to_result` (`pitare/daemon/client.py:884-890`) ne renseigne jamais `quality`. Dans `_filtered` (`catalogue.py:325-338`), choisir 720p/1080p/2160p/4K compare `"1080p" in ""` → tout est filtré. | `catalogue.py:142-146` (combo), `:330-336` (logique) |
| C2 | **Genre/année changent la source silencieusement.** Dès qu'un genre ou une année est set, `_load_server_page` bascule sur la liste `by_genre` (= popular + filtres discover) quelle que soit la liste choisie (trending, top_rated…) ; pour les listes `trakt:` (branche prioritaire `:275-278`) genre/année sont ignorés. La combo liste affiche toujours le choix initial → l'UI ment sur la source affichée. | `catalogue.py:268-285` |
| C3 | **Note min et tris ne couvrent que les items chargés.** Filtrage/tri client-side (`:325-348`) sur au plus `SERVER_PAGE_LIMIT = 100` items ; `client.list()` jette `total_pages`/`total_results`. Un tri « Note » ne trie que la page chargée, et une page de 24 peut sembler vide après filtre note alors que le serveur a la suite. | `catalogue.py:60,325-348` ; `client.py:501-517` ; `vendor/elementum/api/json/mapping.go:135` (`mediaPage` renvoie pourtant `TotalPages`/`TotalResults`) |
| C4 | **Année = QLineEdit + `editingFinished`** : pas de debounce, il faut appuyer sur Entrée, une saisie invalide est ignorée sans feedback. L'onglet Anime a un debounce 400 ms (`anime_tab.py:179-183`), pas le catalogue. | `catalogue.py:157-162` |
| C5 | **Genres hardcodés** (union films+séries, `catalogue.py:52-62`) au lieu de `/api/{kind}/genres?lang=...` qui existe (`client.py:539-543` `genres()`) et retourne les genres localisés **par kind**. Single-select uniquement. | `catalogue.py:52-62,149-155` |
| C6 | **`reload()` ignore un changement de filtre si un worker tourne** (`if self._worker is not None and self._worker.isRunning(): return`). Changement de filtre pendant un chargement = perdu silencieusement. Même bug côté anime. | `catalogue.py:242-247` ; `anime_tab.py:372-376` |
| C7 | **Pas de filtres « vu » / « bibliothèque »** alors que chaque `MediaItem` est annoté par le daemon : `watched`, `in_library`, `in_watchlist`, `in_collection`, `progress` (`openapi.yaml:1232-1252`). Filtrage client-side gratuit. | `openapi.yaml` MediaItem schema |
| C8 | **Pagination serveur imprécise** : exhaustion devinée par `len(results) < SERVER_PAGE_LIMIT` au lieu de `total_pages` ; chargement de la page serveur suivante seulement quand le pager client atteint sa dernière page (`:393-402`). | `catalogue.py:305-311,393-402` |

### 1.2 Onglet Anime — `pitare/ui/anime_tab.py` + `pitare/anime.py`

| # | Problème | Preuve |
|---|----------|--------|
| A1 | Même bug que C6 : `reload()` return si worker en cours → filtre modifié pendant un chargement ignoré. | `anime_tab.py:372-376` |
| A2 | **Pagination AniList plafonnée à 100.** Une seule requête `browse_anime(page=1, per_page=100)` ; `_next_page` incrémente juste la page client sur ces 100 entrées, n'appelle jamais la page 2 AniList. | `anime_tab.py:380` (`per_page=100`), `:425-428` |
| A3 | **Genre single-select.** AniList supporte `genre_in`/`genre_not_in` (`[String]`) mais `MEDIA_FILTER_ARGS` n'expose que `genre: String`. | `anime.py:34-48`, `anime_tab.py:169-173` |
| A4 | **Année = texte libre, `seasonYear` exact uniquement.** Pas de plage (AniList a `startDate_greater`/`startDate_lesser` en FuzzyDateInt), pas de décennie. | `anime_tab.py:174-184,358-361` ; `anime.py:40` |
| A5 | **Le tri manuel écrase le preset de liste** : `sort = self.sort_filter.currentData() or kwargs.get("sort")` → « Saison en cours » peut être triée par titre ; la combo tri n'est pas synchronisée sur le preset. | `anime_tab.py:388-390` |
| A6 | Base solide : format/statut/source/pays/tag/durée/épisodes/adulte + note min (`averageScore_greater`) + sort + recherche texte, tout côté serveur AniList via `browse_anime`. | `anime_tab.py:158-246,348-370` ; `anime.py:191-214` |

### 1.3 Onglet Recherche — `pitare/ui/search_tab.py`

| # | Problème | Preuve |
|---|----------|--------|
| R1 | Section Torrents : filtres qualité + seeders min + tri par colonnes OK, mais **pas de filtre par source (provider), pas de taille min, pas d'exclusion de mots** dans le titre (ex. exclure « cam », « hevc »). | `search_tab.py:223-237,749-773` |
| R2 | Section Films & séries TMDB : **aucun filtre** (type/note/année/genre) alors que `MediaItem` porte `genres` (noms localisés), `year`, `rating`. `client.search(query)` appelé sans `limit`, page 1 seule, pas de « voir plus ». | `search_tab.py:337` ; `client.py:438-453` |
| R3 | La clé i18n `filter.type` existe mais **n'est utilisée nulle part** — pas de sélecteur Tous/Films/Séries/Anime/Torrents. | `i18n.py:148,546` ; grep `filter.type` → i18n seul |
| R4 | Section Anime : aucun filtre. | `search_tab.py:418-422` |

### 1.4 Fiche détail (streams) et Bibliothèque
- Fiche détail : boutons « Toutes qualités / 4K / 1080p / 720p / Seeders ≥ 10 » — OK, concept torrent légitime ici.
- `library_view.py` : filtre titre + tri récents/titre — OK, simple.

## 2. Ce que les API permettent (exploré, sans éditer vendor/)

### 2.1 Daemon (Go) — API JSON existante (`vendor/elementum/api/json/openapi.yaml`)
- `GET /api/{movies|shows}/lists/{list}` : listes `popular, trending, top_rated, now_playing|on_the_air, upcoming, by_genre` + params `genre` (int, **requis pour by_genre**), `year` (int 1870-2100), `page`, `limit`, `lang`. **Côté serveur, genre/year ne s'appliquent que via `by_genre`** (et popular/now_playing qui passent les filtres à TMDB) ; `trending`/`top_rated`/`upcoming` les ignorent (`api/json/catalog.go:109-146`).
- `GET /api/search?query&type(movie|show)&page&limit&lang` : texte seul, `MediaItemPage`.
- `GET /api/{movies|shows}/genres?lang` : genres localisés par kind (`client.genres()` existe).
- `GET /api/trakt/{media}/lists/{chart}?page&limit&lang` : charts publics.
- `MediaItemPage` = `{items, page, limit, total_pages, total_results}` (`mapping.go:135`) — **la pagination exacte est disponible, le client la jette aujourd'hui**.
- `MediaItem` annoté : `type, tmdb_id, title, year, overview, poster, backdrop, rating, genres[] (noms), in_library, in_collection, in_watchlist, watched, progress` → filtres client-side fiables (note, année, genre par nom localisé, vu, bibliothèque).

### 2.2 Daemon — patch possible (mécanisme `patches/elementum/`, appliqué au build CI)
- `patches/elementum/*.patch` est le seul moyen de modifier le daemon ; la CI `build-packages.yml` (jobs `daemon-windows`, `daemon-linux-amd64`, `daemon-linux-arm64`) fait `git apply patches/elementum/*.patch` sur l'arbre vendoré puis `make`. Go est installé en local → validation `go build`/`go test` faisable avant push.
- Le daemon a **déjà toute la mécanique TMDB discover** : `tmdb.DiscoverMovies(napping.Params, lang, page, perPage)` (`tmdb/movie.go:290`) et `DiscoverShows` (`tmdb/show.go:291`) appellent `/discover/movie|tv` ; le mapping query→params existe dans `api/advanced_search.go:80-125` (`advancedSearchParams`) : `with_genres` (virgule = AND, pipe = OR), `primary_release_date.gte/lte` (ou `first_air_date` pour les séries), `sort_by` (popularity/rating+votes100/votes/newest/oldest/title), `with_original_language`, `with_origin_country`, `with_cast` (films).
- **Conclusion :** un patch `0003-api-discover.patch` peut exposer `GET /api/{movies|shows}/discover?...` → `MediaItemPage` annoté, en ~120 lignes de Go + test, en réutilisant `movieItems/showItems`, `mediaPage`, `annotate` (`api/json/catalog.go`, `mapping.go`). C'est le gisement principal pour des filtres serveur riches (multi-genres, plage d'années, langue d'origine, tri serveur, note min via `vote_average.gte` + `vote_count.gte`).
- Le binaire daemon est embarqué dans l'exe Windows (`pitare.spec:21` : `build/bin/elementum.exe` buildé par CI) et installé dans `/usr/bin` pour les .deb → **le patch ne prend effet qu'à la prochaine release daemon** : le client doit détecter le 404 sur `/api/*/discover` et retombe sur `by_genre` + filtres client-side.

### 2.3 AniList (appel direct Python, `pitare/anime.py`) — le gisement le plus riche, aucune dépendance daemon
- `browse_anime` envoie déjà `Page.media(type: ANIME, sort:, search:, <MEDIA_FILTER_ARGS>)` ; `MEDIA_FILTER_ARGS` (`anime.py:34-48`) est extensible à volonté côté Python : ajouter `genre_in`/`genre_not_in` (`[String]`), `tag_in`/`tag_not_in`, `startDate_greater`/`startDate_lesser` (`FuzzyDateInt`, ex. `20200000`), `season`, `averageScore_lesser`, `episodes_lesser`, `duration_lesser`, `popularity_greater`, `format_in`, `status_in`, `source_in`.
- `PageInfo { total, hasMore }` existe côté AniList → pagination serveur réelle pour l'onglet Anime.
- `GenreCollection` / `TagCollection` déjà fetchés (`anime.py:85-86,220`) → multi-genres en liste checkable.

### 2.4 Modèle cible (à implémenter partout)
1. **La liste choisie = la source.** Les filtres ne changent jamais la source silencieusement ; s'ils la complètent côté serveur (discover), un chip « filtres actifs » + reset le signale.
2. **Serveur d'abord** quand l'API le permet : TMDB discover (patch) pour genre multi/plage/tri/langue/note ; AniList browse pour l'anime. **Client-side ensuite** sur items annotés (note, vu, bibliothèque, genre par nom) avec **auto-chargement des pages serveur suivantes tant que la page filtrée fait moins de PAGE_SIZE** (cap 500 items pour rester fluide), en s'appuyant sur `total_pages`.
3. **Jamais de filtre ignoré** : si un chargement est en cours, on l'annule coopérativement et on relance avec le dernier état (pattern déjà utilisé par `search_tab._on_search`).
4. **Feedback immédiat** : debounce 300-400 ms sur les champs texte, QSpinBox pour les années, combos synchronisées, compteur « n affichés / m chargés ».

## 3. Priorisation

- **P0 (bugs, utilisateur impacté aujourd'hui)** : C1 (qualité vide la grille), C6/A1 (filtre ignoré pendant chargement), A2 (anime plafonné à 100), C4 (année sans debounce).
- **P1 (cohérence/pertinence)** : C2, C3+C8 (pagination exacte + auto-load), C5 (genres API par kind), C7 (filtres vu/biblio), R2+R3 (filtres recherche média + type).
- **P2 (richesse)** : patch discover + panneau avancé catalogue (Task 6-7), A3/A4/A5 (anime multi-genres, plage, synchro tri), R1 (filtres torrents source/taille/exclusions).
- **P3 (polish)** : chips « filtres actifs » + reset, factorisation `pitare/ui/filters.py` si utilisé ≥ 2 fois, i18n/captures/CHANGELOG.

---

## 4. Tâches

### Task 1: Client daemon — méthodes « page » + `discover_page` avec fallback 404 (fondation, P0/P1)

**Files:**
- Modify: `pitare/daemon/client.py`
- Test: `tests/test_daemon_client.py`

- [ ] **Step 1: failing tests** (append to `tests/test_daemon_client.py`, helpers `make_response`/`FakeSession`/`client_with` existants) :

```python
def test_list_page_keeps_pagination_meta():
    client = client_with({"api/movies/lists/popular": {"items": [{"title": "A", "type": "movie"}],
                                                        "page": 2, "limit": 100,
                                                        "total_pages": 9, "total_results": 850}})
    page = client.list_page("movies", "popular", page=2, limit=100)
    assert page.total_pages == 9 and page.total_results == 850 and page.page == 2
    assert [r.title for r in page.items] == ["A"]

def test_search_page_passes_limit_and_parses_meta():
    client = client_with({"api/search": {"items": [{"title": "Matrix", "type": "movie"}],
                                         "page": 1, "limit": 20, "total_pages": 3, "total_results": 55}})
    page = client.search_page("matrix", media_type="movie", page=1, limit=20)
    assert page.items[0].extra["title"] == "Matrix" and page.total_pages == 3
    # la requete a bien embarque limit=20
    seen = client._session.requests[-1]
    assert seen["params"]["limit"] == 20

def test_discover_page_404_raises_not_found():
    client = client_with({"api/movies/discover": (404, {"error": "not found"})})
    with pytest.raises(DaemonError) as exc:
        client.discover_page("movies", params={"with_genres": "28"})
    assert exc.value.status == 404

def test_discover_page_builds_query_params():
    client = client_with({"api/movies/discover": {"items": [], "page": 1, "limit": 100,
                                                    "total_pages": 0, "total_results": 0}})
    client.discover_page("movies", params={"with_genres": "28|12", "sort_by": "vote_average.desc"},
                         page=1, limit=100)
    sent = client._session.requests[-1]["params"]
    assert sent["with_genres"] == "28|12" and sent["sort_by"] == "vote_average.desc"
    assert sent["page"] == 1 and sent["limit"] == 100
```

- [ ] **Step 2:** run `py -3.12 -m pytest tests/test_daemon_client.py -k "list_page or search_page or discover" -v` → FAIL (AttributeError).
- [ ] **Step 3:** implement in `client.py` (after `list()` ~line 517) :

```python
@dataclass
class MediaPage:
    items: list            # list[TorrentResult]
    page: int
    limit: int
    total_pages: int
    total_results: int

def _page_of(self, data: dict) -> "MediaPage":
    items = data.get("items", data.get("results", [])) if isinstance(data, dict) else data
    items = [self._media_to_result(i) for i in items if isinstance(i, dict)]
    return MediaPage(
        items=items,
        page=int(data.get("page") or 1) if isinstance(data, dict) else 1,
        limit=int(data.get("limit") or len(items)) if isinstance(data, dict) else len(items),
        total_pages=int(data.get("total_pages") or 1) if isinstance(data, dict) else 1,
        total_results=int(data.get("total_results") or len(items)) if isinstance(data, dict) else len(items),
    )

def list_page(self, media_kind, list_name, genre=None, year=None, page=1, limit=None) -> MediaPage:
    kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
    params = {"page": int(page)}
    if genre: params["genre"] = int(genre)
    if year: params["year"] = int(year)
    if limit: params["limit"] = int(limit)
    data = self._get(f"api/{kind}/lists/{quote(str(list_name), safe='')}", params=params, timeout=60.0)
    return self._page_of(data)

def search_page(self, query, media_type=None, page=1, limit=None) -> MediaPage:
    """Comme search() mais en conservant la pagination ; un seul type par appel côté daemon."""
    api_type = {"film": "movie", "serie": "show", "tv": "show"}.get(media_type or "", media_type or "movie")
    if api_type not in ("movie", "show"):
        api_type = "movie"
    params = {"query": query, "type": api_type, "page": int(page)}
    if limit: params["limit"] = int(limit)
    return self._page_of(self._get("api/search", params=params))

def discover_page(self, media_kind, params: dict, page=1, limit=100) -> MediaPage:
    """GET /api/{movies|shows}/discover (patch 0003). Leve DaemonError(status=404) sur un
    daemon non patche : l'UI retombe alors sur list_page('by_genre') + filtres client."""
    kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
    q = {str(k): str(v) for k, v in params.items() if v not in (None, "", [])}
    q["page"] = int(page)
    q["limit"] = int(limit)
    try:
        data = self._get(f"api/{kind}/discover", params=q, timeout=60.0)
    except DaemonError as exc:
        if getattr(exc, "status", None) == 404:
            raise
        raise
    return self._page_of(data)
```

(`DaemonError` doit porter `status` : vérifier `_request` ligne 356-384, ajouter `self.status = status_code` sur l'exception si absent — test : `test_daemon_error_carries_status`.)

- `list()`/`search()` existants restent inchangés (callers : `anime.py:268,305`, `command_palette.py:126`, `search_tab.py:337,626,630`, `catalogue.py:278-283`) et délèguent éventuellement à `list_page(...).items`.
- [ ] **Step 4:** tests pass ; run complet en background : `tools.process.start` → `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest -v -q` log dans `C:\Users\hz230\.vibe\tmp\pytest-v.log`, lire le log (386+ tests verts attendus).
- [ ] **Step 5:** commit `feat(client): list_page/search_page/discover_page avec meta pagination + fallback 404`.

### Task 2: Catalogue — supprimer le filtre Qualité cassant (C1, P0)

**Files:**
- Modify: `pitare/ui/catalogue.py:142-146,325-338`
- Test: `tests/test_ui_catalogue.py`

- [ ] **Step 1:** test : construire `CatalogueWidget` avec stub client (pattern existant dans `test_ui_catalogue.py`), poser `quality_filter` à « 1080p » si le widget existe encore → aujourd'hui la grille est vide ; après fix le widget n'a plus de `quality_filter` et `_filtered()` retourne tous les items. Test :

```python
def test_catalogue_has_no_quality_filter_and_keeps_all_items():
    w = make_catalogue_widget()  # helper existant
    assert not hasattr(w, "quality_filter")
    w.all_results = [make_result("A"), make_result("B")]  # quality=None, items TMDB
    assert len(w._filtered()) == 2
```
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** supprimer le bloc `quality_filter` (`:142-146`) et la logique qualité dans `_filtered` (`:327-338` devient uniquement filtre note) :

```python
def _filtered(self) -> list[TorrentResult]:
    rating_min = self.rating_filter.currentData()
    items = [r for r in self.all_results
             if rating_min is None or _rating_of(r) >= float(rating_min)]
    ...  # tri inchangé
```
- [ ] **Step 4:** tests + run background complet verts.
- [ ] **Step 5:** captures (`scripts/capture_screenshots.py`, offscreen) + commit `fix(catalogue): supprime le filtre qualite (items TMDB sans quality, vidait la grille)`.

### Task 3: Pattern « dernier état gagne » pour reload() (C6/A1, P0)

**Files:**
- Modify: `pitare/ui/catalogue.py` (`reload` `:240-247`), `pitare/ui/anime_tab.py` (`reload` `:372-394`)
- Modify: `pitare/ui/workers.py` (helper `cancel_worker` existe déjà)
- Test: `tests/test_ui_catalogue.py`, nouveau `tests/test_ui_anime_tab.py` (ou existant)

- [ ] **Step 1:** test catalogue : poser `genre_filter` à une valeur pendant qu'un worker est en cours (stub worker qui bloque sur un event) → après le fix, un nouveau worker est relancé avec le nouvel état au lieu d'être ignoré :

```python
def test_reload_during_running_worker_restarts_with_latest_state():
    w, worker = make_catalogue_with_blocking_worker()
    w.genre_filter.setCurrentIndex(2)   # declenche reload() pendant que worker tourne
    assert w._worker is not worker       # l'ancien a ete annule, un nouveau a ete lance
    assert w._pending_genre == w.genre_filter.currentData()  # etat courant retenu
```
- [ ] **Step 2:** run → FAIL (aujourd'hui `reload` return, `w._worker is worker`).
- [ ] **Step 3:** dans `catalogue.py` et `anime_tab.py`, remplacer le `return` par cancel+relaunch :

```python
def reload(self) -> None:
    if self._worker is not None and self._worker.isRunning():
        self._release_worker()  # annulation cooperative (graveyard), puis on relance
    ...  # corps existant (page=0, _load_server_page(first=True))
```

Idem `anime_tab.reload()` (`:372-376`). Le debounce existant sur le texte année reste.
- [ ] **Step 4:** tests verts + run background complet.
- [ ] **Step 5:** captures + commit `fix(catalogue,anime): un filtre change pendant un chargement relance le worker au lieu d'etre ignore`.

### Task 4: Catalogue — année en QSpinBox + genres depuis l'API par kind (C4, C5, P0/P1)

**Files:**
- Modify: `pitare/ui/catalogue.py:52-62,148-162`
- Test: `tests/test_ui_catalogue.py`

- [ ] **Step 1:** tests :

```python
def test_year_filter_is_spinbox_with_all_special_value():
    w = make_catalogue_widget()
    assert isinstance(w.year_filter, QSpinBox)
    assert w.year_filter.minimum() == 1870 and w.year_filter.maximum() == 2100
    assert w.year_filter.value() == 1870 and w.year_filter.specialValueText()  # "Toutes"

def test_genres_loaded_from_api_per_kind_and_cached(tmp_path):
    client = FakeClient(genres={"movies": [{"id": 28, "name": "Action"}],
                                 "shows": [{"id": 10759, "name": "Action & Aventure"}]})
    w = CatalogueWidget(client, kind="shows")
    w._on_genres(client.genres("shows"))  # simule le retour du worker
    ids = [w.genre_filter.itemData(i) for i in range(w.genre_filter.count())]
    assert 10759 in ids and 28 not in ids
```
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** dans `catalogue.py` : supprimer la constante `GENRES` ; `year_filter` devient :

```python
self.year_filter = QSpinBox()
self.year_filter.setRange(1870, 2100)
self.year_filter.setSpecialValueText(tr("filter.year.all"))
self.year_filter.valueChanged.connect(self.reload)
```

(le serveur valide déjà 1870-2100, `catalog.go:88-89`.) Genres : au `__init__`, lancer un `_ListWorker(lambda: self.client.genres(self.kind))` (pattern `_start_genres` de `anime_tab.py:330-345`), peupler `genre_filter` au retour avec `blockSignals` + restauration du `currentData` ; cache process `self._genre_cache` par kind. `_load_server_page` lit `int(self.year_filter.text())` → remplacer par `None if value == minimum else value`.
- [ ] **Step 4:** i18n : ajouter `filter.year.all` fr « Toutes » / en « All » (`pitare/i18n.py` près de `:249-251`). Tests verts + run background.
- [ ] **Step 5:** captures + commit `feat(catalogue): annee en spinbox 1870-2100, genres depuis /api/{kind}/genres localises`.

### Task 5: Catalogue — pagination exacte + filtres client-side (note, vu, biblio) + auto-load (C2, C3, C7, C8, P1)

**Files:**
- Modify: `pitare/ui/catalogue.py` (`_load_server_page`, `_on_server_page`, `_filtered`, `_render_page`, `_next_page`, barre de filtres)
- Test: `tests/test_ui_catalogue.py`

- [ ] **Step 1:** tests :

```python
def test_on_server_page_uses_total_pages_for_exhaustion():
    w = make_catalogue_widget()
    w._on_server_page_with_meta(items=[make_result("A")], total_pages=5, page=1)
    assert w.server_exhausted is False and w.server_page == 1
    w._on_server_page_with_meta(items=[], total_pages=5, page=5)
    assert w.server_exhausted is True

def test_filtered_applies_rating_watched_library():
    w = make_catalogue_widget()
    w.all_results = [
        make_result("A", extra={"rating": 8.5, "watched": False, "in_library": False}),
        make_result("B", extra={"rating": 5.0, "watched": True,  "in_library": True}),
    ]
    w.rating_filter.setCurrentIndex(2)          # >= 7.0
    assert [r.title for r in w._filtered()] == ["A"]
    w.rating_filter.setCurrentIndex(0)
    w.watched_filter.setCurrentIndex(1)         # "Non vus"
    assert [r.title for r in w._filtered()] == ["A"]

def test_render_auto_loads_next_server_page_when_filtered_page_empty():
    w = make_catalogue_widget()
    w.all_results = []            # page serveur 1 chargee, tout est filtre par la note
    w.rating_filter.setCurrentIndex(3)  # >= 8
    w.server_exhausted = False
    w._maybe_load_more = MagicMock()
    w._render_page()
    w._maybe_load_more.assert_called_once()
```
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** refonte de `catalogue.py` :
  - `_load_server_page` utilise `client.list_page(...)` (ou `trakt` → wrapper page) et stocke `self._last_page_meta`.
  - `_on_server_page(results, first, meta)` : `server_exhausted = meta.page >= meta.total_pages`.
  - `_filtered()` ajoute filtres client-side : note min (existant), `watched_filter` combo [Tous, Non vus, Vus] sur `extra.watched`, `library_filter` combo [Tous, Dans ma bibliothèque, Hors bibliothèque] sur `extra.in_library` (None = on ignore l'item pour ce filtre seulement s'il est False/True… règle : `watched is None` → item gardé).
  - `_render_page()` : après filtrage, si `len(items_page) == 0 and not server_exhausted` → `_load_server_page()` (auto-load) ; idem dans `_next_page` quand on atteint la fin ET que la page filtrée courante est pleine mais qu'une page serveur suivante existe. Cap : `MAX_LOADED = 500` items (`server_page * limit >= 500` → stop).
  - Barre : ajouter les deux combos `watched_filter`, `library_filter` + `count_label` affiche « n affichés / m chargés » (`tr("catalog.count.filtered")`).
  - **C2 :** la source reste la liste choisie ; si genre/année sont set ET que la liste n'est pas `by_genre`, le filtrage genre/année se fait **client-side** (genres names de `extra["genres"]` comparés à `tr(f"genre.{gid}")`, année via `_year_of`) au lieu de basculer sur `by_genre` ; `by_genre` reste dispo comme entrée explicite « Par genre » dans `LISTS_BY_KIND`. Trakt + genre → filtrage client-side idem.
- [ ] **Step 4:** i18n fr/en des nouvelles clés ; tests verts ; run background complet.
- [ ] **Step 5:** captures + commit `feat(catalogue): pagination exacte (total_pages), filtres note/vu/biblio client-side, auto-load, la liste choisie reste la source`.

### Task 6: Patch daemon `0003-api-discover.patch` (P2, unlock filtres serveur riches)

**Files:**
- Create: `patches/elementum/0003-api-discover.patch`
- Modify: `patches/elementum/README.md` (documenter le patch)

Le patch ajoute (dans `vendor/elementum/`, jamais édité à la main — on génère le patch depuis un arbre temporaire) :

- `api/json/discover.go` (nouveau) :

```go
package jsonapi

import (
	"net/http"
	"strconv"
	"strings"

	"github.com/gin-gonic/gin"
	"github.com/elgatito/elementum/napping"
	"github.com/elgatito/elementum/tmdb"
)

// DiscoverMovies / DiscoverShows : GET /api/movies/discover, /api/shows/discover
// Query params -> napping.Params TMDB discover (cf. api/advanced_search.go advancedSearchParams) :
// with_genres (28,12 = AND / 28|12 = OR), with_original_language (fr|en), primary_release_date.gte/lte
// (first_air_date.* pour shows), sort_by (whitelist), vote_average.gte, vote_count.gte,
// with_origin_country, with_cast (movies), page, limit, lang.
var discoverSorts = map[string]bool{
	"popularity.desc": true, "popularity.asc": true,
	"vote_average.desc": true, "vote_average.asc": true,
	"vote_count.desc": true, "release_date.desc": true, "release_date.asc": true,
	"title.asc": true, "name.asc": true, "first_air_date.desc": true, "first_air_date.asc": true,
}

func discoverParams(c *gin.Context, mediaType string) napping.Params {
	dateField := "primary_release_date"
	titleField := "title"
	if mediaType == "shows" {
		dateField, titleField = "first_air_date", "name"
	}
	p := napping.Params{}
	if v := c.Query("with_genres"); v != "" { p["with_genres"] = v }
	if v := c.Query("with_original_language"); v != "" { p["with_original_language"] = v }
	if v := c.Query("with_origin_country"); v != "" { p["with_origin_country"] = v }
	if v := c.Query("with_cast"); v != "" && mediaType == "movies" { p["with_cast"] = v }
	if v := c.Query("vote_average.gte"); v != "" { p["vote_average.gte"] = v }
	if v := c.Query("vote_count.gte"); v != "" { p["vote_count.gte"] = v }
	if v := c.Query("date.gte"); v != "" { p[dateField+".gte"] = v + "-01-01" }
	if v := c.Query("date.lte"); v != "" { p[dateField+".lte"] = v + "-12-31" }
	if s := c.DefaultQuery("sort_by", "popularity.desc"); discoverSorts[s] {
		if s == "release_date.desc" || s == "release_date.asc" { s = dateField + "." + strings.TrimPrefix(s, "release_date.") }
		if s == "title.asc" { s = titleField + ".asc" }
		if s == "name.asc" { s = titleField + ".asc" }
		p["sort_by"] = s
	}
	return p
}

func (Server) DiscoverMovies(c *gin.Context) {
	page, _ := strconv.Atoi(c.DefaultQuery("page", "1"))
	limit, _ := strconv.Atoi(c.DefaultQuery("limit", "20"))
	if limit < 1 || limit > 100 { limit = 20 }
	lang := c.DefaultQuery("lang", "")
	movies, total := tmdb.DiscoverMovies(discoverParams(c, "movies"), lang, page, limit, tmdb.Lite)
	if total < 0 {
		fail(c, tmdbFailed)
		return
	}
	c.JSON(http.StatusOK, mediaPage(annotate(movieItems(movies)), total, page, limit))
}

func (Server) DiscoverShows(c *gin.Context) {
	page, _ := strconv.Atoi(c.DefaultQuery("page", "1"))
	limit, _ := strconv.Atoi(c.DefaultQuery("limit", "20"))
	if limit < 1 || limit > 100 { limit = 20 }
	lang := c.DefaultQuery("lang", "")
	shows, total := tmdb.DiscoverShows(discoverParams(c, "shows"), lang, page, limit, tmdb.Lite)
	if total < 0 {
		fail(c, tmdbFailed)
		return
	}
	c.JSON(http.StatusOK, mediaPage(annotate(showItems(shows)), total, page, limit))
}
```

- `api/json/server.go` : dans `Register()` (ligne ~36), après les routes générées :

```go
	group.GET("/movies/discover", Server{}.DiscoverMovies)
	group.GET("/shows/discover", Server{}.DiscoverShows)
```

- `api/json/discover_test.go` (nouveau, pattern de `server_test.go`) : test que `discoverParams` mappe `with_genres=28|12`, `date.gte/lte` → `primary_release_date.gte=2020-01-01`, sort whitelist (un sort invalide retombe sur popularity.desc), limit clampé à 100.

- [ ] **Step 1:** créer l'arbre de travail : `cp -r vendor/elementum /tmp/elem-patch && cd /tmp/elem-patch && git init -q . && git add -A && git commit -qm base` puis écrire les 3 fichiers ci-dessus, `git add -A && git diff --cached > /c/Users/hz230/dev/Pitare/patches/elementum/0003-api-discover.patch` (ajuster le diff pour exclure le commit base : générer avec `git diff` après un commit, ou `git format-patch`).
- [ ] **Step 2:** validation locale : `cd /tmp/elem-patch && git apply --check /c/Users/hz230/dev/Pitare/patches/elementum/0003-api-discover.patch` sur arbre pristine ; puis `go build ./...` et `go test ./api/json/ -run Discover -v` avec `"/c/Program Files/Go/bin/go"` (ou `go` si dans le PATH) → build OK, tests OK.
- [ ] **Step 3:** mettre à jour `patches/elementum/README.md` (section 0003 : quoi, fichiers, pourquoi, fallback client 404).
- [ ] **Step 4:** commit `feat(daemon): patch 0003 expose GET /api/{movies|shows}/discover (TMDB discover, MediaItemPage annotee)`. **Ne PAS builder l'exe ici** : le daemon est buildé par la CI à la prochaine release ; le client prévoit le fallback (Task 1/7).

### Task 7: Catalogue — panneau « Découverte avancée » via discover (P2, avec fallback)

**Files:**
- Modify: `pitare/ui/catalogue.py`, `pitare/daemon/client.py` (rien de plus), `pitare/i18n.py`
- Test: `tests/test_ui_catalogue.py`

- [ ] **Step 1:** tests :

```python
def test_advanced_panel_uses_discover_when_available():
    client = FakeClient(discover=True)   # /api/movies/discover repond 200
    w = make_catalogue_widget(client=client)
    w.adv_genres_set = {28, 12}
    w.adv_sort_set("vote_average.desc")
    w._load_server_page(first=True)
    req = client.requests[-1]
    assert req.path == "api/movies/discover"
    assert req.params["with_genres"] == "28|12"   # mode OR par defaut
    assert req.params["sort_by"] == "vote_average.desc"

def test_advanced_panel_falls_back_to_by_genre_on_404():
    client = FakeClient(discover_404=True)
    w = make_catalogue_widget(client=client)
    w.genre_filter.setCurrentIndex(2)
    w._load_server_page(first=True)
    assert client.requests[-1].path.endswith("/lists/by_genre")
```
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** UI : bouton « Avancé » (comme `anime_tab.py:198-205`) ouvrant un panneau avec : liste checkable de genres (depuis `client.genres(kind)`, mode AND `,` / OR `|` via un QComboBox), langue d'origine (combo : toutes, fr, en, ja, ko, …), plage d'années (2 QSpinBox 1870-2100), tri serveur (combo : pertinence/popularité, note, nb de votes, plus récent, plus ancien, titre), note min (QSpinBox 0-10 → `vote_average.gte` + `vote_count.gte=50`), pays d'origine (combo). Quand le panneau a au moins un filtre actif → `_load_server_page` appelle `client.discover_page(kind, params, page, limit)` ; sur `DaemonError.status == 404` → fallback `list_page(kind, "by_genre", genre=premier_genre, year=...)` + filtres client-side (Task 5). Sans filtre avancé → comportement Task 5.
- [ ] **Step 4:** i18n fr/en ; tests ; run background complet.
- [ ] **Step 5:** captures + commit `feat(catalogue): panneau decouverte avancee (TMDB discover via patch 0003, fallback by_genre sur 404)`.

### Task 8: Recherche — filtres section Films & séries + type + « voir plus » (R2, R3, P1)

**Files:**
- Modify: `pitare/ui/search_tab.py` (`_on_search`, `_render`, nouvelle barre de filtres au-dessus de la section media), `pitare/daemon/client.py` (rien, `search_page` de Task 1), `pitare/i18n.py`
- Test: nouveau `tests/test_ui_search_filters.py` (ou dans `test_ui_search_tab.py` existant — vérifier)

- [ ] **Step 1:** tests :

```python
def test_search_media_section_filters_type_rating_year_genre_client_side():
    tab = make_search_tab()
    tab.tmdb_results = [
        make_media("Film A", type="movie", rating=8.0, year=2020, genres=["Action"]),
        make_media("Serie B", type="show", rating=6.0, year=2024, genres=["Drame"]),
    ]
    tab.media_type_filter.setCurrentIndex(1)      # Films
    assert [r.title for r in tab._filtered_tmdb()] == ["Film A"]
    tab.media_type_filter.setCurrentIndex(0)      # Tous
    tab.media_rating_filter.setCurrentIndex(2)    # >= 7
    assert [r.title for r in tab._filtered_tmdb()] == ["Film A"]

def test_search_media_loads_next_page_on_voir_plus():
    tab = make_search_tab()
    tab._tmdb_page = tab.client.search_page("matrix", page=1, limit=20)
    tab._on_media_voir_plus()
    assert tab._tmdb_page.page == 2
    assert tab.client.requests[-1]["params"]["page"] == 2
```
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** `search_tab.py` : barre de filtres au-dessus de `sec_media` : combo Type [Tous, Films, Séries] (clé `filter.type` existante), note min (combo comme catalogue), année (QSpinBox 1870-2100 special « Toutes »), genre (combo depuis `client.genres(kind)` — un seul kind à la fois : peupler movies+shows fusionnés, filtrage client-side sur `extra["genres"]` noms) ; bouton « Voir plus » sous la grille media quand `total_pages > page` → `client.search_page(query, page+1, limit=20)` en worker, append aux résultats. `_filtered_tmdb()` applique ces filtres client-side. La recherche anime reste sans filtre (section séparée, P3 éventuel).
- [ ] **Step 4:** i18n ; tests ; run background complet.
- [ ] **Step 5:** captures + commit `feat(recherche): filtres type/note/annee/genre sur les resultats TMDB + voir plus pagine`.

### Task 9: Recherche — filtres torrents : source, taille min, exclusions (R1, P2)

**Files:**
- Modify: `pitare/ui/search_tab.py:223-237,758-773`
- Test: `tests/test_ui_search_tab.py`

- [ ] **Step 1:** tests :

```python
def test_raw_filters_source_size_exclusions():
    tab = make_search_tab()
    tab.results = [
        make_raw("Movie.2020.1080p.WEB-DL", source="YTS", size=2_000_000_000, seeders=50),
        make_raw("Movie.2020.1080p.CAM",    source="1337x", size=700_000_000, seeders=12),
        make_raw("Movie.2020.720p",          source="YTS", size=900_000_000, seeders=30),
    ]
    assert len(tab._sorted()) == 3
    tab.excl_edit.setText("cam")                 # exclusion titre
    assert [r.title for r in tab._sorted()] == ["Movie.2020.1080p.WEB-DL", "Movie.2020.720p"]
    tab.size_min_filter.setValue(1)               # >= 1 Go
    assert [r.title for r in tab._sorted()] == ["Movie.2020.1080p.WEB-DL"]
    tab.source_filter.setCurrentText("YTS")
    assert [r.title for r in tab._sorted()] == ["Movie.2020.1080p.WEB-DL"]
```
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** ajouter dans la barre raw (`:223-237`) : `source_filter` QComboBox peuplée dynamiquement à chaque `_render` (valeurs distinctes de `r.source`, triées, « Tous » en premier, sans perdre la sélection si encore présente), `size_min_filter` QSpinBox en Go (0 = toutes, special value « Toutes »), `excl_edit` QLineEdit placeholder « Exclure (ex. cam hevc web-dl) » avec debounce 300 ms → `_render`. `_sorted()` applique : source exacte, `size >= min*1e9`, aucun mot d'exclusion (insensible à la casse) dans `title.lower()`.
- [ ] **Step 4:** i18n (`raw.filter.source`, `raw.filter.size`, `raw.filter.exclude(.placeholder)`) ; tests ; run background.
- [ ] **Step 5:** captures + commit `feat(recherche): filtres torrents source/taille min/exclusions de mots`.

### Task 10: Anime — `browse_anime` : filtres etendus + pagination (A2/A3/A4 back, P1/P2)

**Files:**
- Modify: `pitare/anime.py:34-54,75-84,191-214`
- Test: `tests/test_anime.py` (existe ? sinon créer)

- [ ] **Step 1:** tests :

```python
def test_browse_query_declares_new_filter_args():
    q = anime.BROWSE_QUERY
    for arg in ("genre_in", "genre_not_in", "tag_in", "tag_not_in",
                "startDate_greater", "startDate_lesser", "season"):
        assert f"${arg}" in q

def test_browse_anime_page_returns_has_more():
    data = {"data": {"Page": {"pageInfo": {"total": 500, "hasMore": True}, "media": []}}}
    entries, has_more, total = anime.browse_anime_page(filters={"genre_in": ["Action"]}, page=1,
                                                       per_page=50, fake=data)
    assert has_more is True and total == 500
    assert "genre_in" in data_sent_variables  # via session fake
```
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** `anime.py` : étendre `MEDIA_FILTER_ARGS`/`_FILTER_VAR_TYPES` :

```python
MEDIA_FILTER_ARGS = {
    ... existant ...,
    "genre_in": "genre_in", "genre_not_in": "genre_not_in",       # [String]
    "tag_in": "tag_in", "tag_not_in": "tag_not_in",               # [String]
    "startDate_greater": "startDate_greater", "startDate_lesser": "startDate_lesser",  # FuzzyDateInt
    "season": "season",                                            # MediaSeason
}
_FILTER_VAR_TYPES = {
    ... existant ...,
    "genre_in": "[String]", "genre_not_in": "[String]",
    "tag_in": "[String]", "tag_not_in": "[String]",
    "startDate_greater": "FuzzyDateInt", "startDate_lesser": "FuzzyDateInt",
}
```

`BROWSE_QUERY` gains `pageInfo { total hasMore }` et `browse_anime_page(...) -> tuple[list[AnimeEntry], bool, int]` (parse `pageInfo`). `browse_anime` délègue à `browse_anime_page` et retourne la liste (compat).
- [ ] **Step 4:** tests verts ; run background complet.
- [ ] **Step 5:** commit `feat(anime): filtres AniList etendus (genre_in/not_in, tags, plage de dates, saison) + hasMore`.

### Task 11: Onglet Anime — pagination serveur + multi-genres + année combo + synchro tri (A2, A3, A4, A5)

**Files:**
- Modify: `pitare/ui/anime_tab.py`
- Test: `tests/test_ui_anime_tab.py` (créer si absent)

- [ ] **Step 1:** tests :

```python
def test_next_page_fetches_anilist_page_2_when_client_page_exhausted():
    tab = make_anime_tab()
    tab.entries = [make_entry(i) for i in range(24)]   # page client pleine
    tab._has_more = True
    tab._next_page()
    assert tab._anilist_page == 2                     # nouveau fetch page 2 (per_page=24)
    assert tab._fetch_calls[-1] == {"page": 2, "per_page": 24}

def test_year_combo_maps_decade_to_start_date_range():
    tab = make_anime_tab()
    tab.year_filter.setCurrentIndex(tab.year_filter.findText("2020s"))
    f = tab._collect_filters()
    assert f["startDate_greater"] == 20200000 and f["startDate_lesser"] == 20300000

def test_multi_genre_and_mode():
    tab = make_anime_tab()
    tab._set_checked_genres(["Action", "Aventure"], exclude=False)
    assert tab._collect_filters()["genre_in"] == ["Action", "Aventure"]
    tab._set_checked_genres(["Hentai"], exclude=True)
    assert tab._collect_filters()["genre_not_in"] == ["Hentai"]

def test_sort_combo_syncs_with_list_preset():
    tab = make_anime_tab()
    tab.list_filter.setCurrentIndex(3)   # "Top" -> SCORE_DESC
    assert tab.sort_filter.currentData() == "SCORE_DESC"
```
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** `anime_tab.py` : per_page=24 (PAGE_SIZE) ; état `_anilist_page`, `_has_more` ; `_next_page` : si page client == dernière ET `_has_more` → worker `browse_anime_page(page=_anilist_page+1, per_page=24, ...)` puis append (et re-render), sinon page client suivante. Année : remplacer QLineEdit par QComboBox [Toutes, 2026, 2025, 2024, 2020s, 2010s, 2000s, 1990s, avant 1990] → `seasonYear` pour une année exacte, `startDate_greater/lesser` pour une décennie/« avant ». Genres : dans le panneau avancé, QListWidget checkable alimenté par `genre_collection()` + QComboBox mode [Inclure (AND), Exclure] → `genre_in`/`genre_not_in`. Tri : à la sélection d'une liste avec preset sort, poser `sort_filter` sur ce preset (blockSignals pendant).
- [ ] **Step 4:** i18n ; tests ; run background complet.
- [ ] **Step 5:** captures + commit `feat(anime): pagination AniList reelle, multi-genres in/excl, plage d'annees, tri synchro avec la liste`.

### Task 12: Finition — chips filtres actifs + i18n + captures + CHANGELOG (P3)

**Files:**
- Modify: `pitare/ui/catalogue.py`, `pitare/ui/anime_tab.py`, `pitare/ui/search_tab.py` (ligne de chips sous la barre de filtres : un chip par filtre actif, clic = reset de ce filtre, + bouton « Tout effacer »), `pitare/i18n.py`, `CHANGELOG.md`
- Optionnel (YAGNI, seulement si utilisé ≥ 2 fois) : extraire `pitare/ui/filters.py` (YearSpin, peuplement combo genres, debounce helper, `FilterChips` widget).

- [ ] **Step 1:** test : poser 2 filtres → 2 chips visibles ; clic chip genre → `genre_filter` back to index 0 ; « Tout effacer » → tous les filtres reset :

```python
def test_filter_chips_reflect_active_filters_and_reset():
    w = make_catalogue_widget()
    w.genre_filter.setCurrentIndex(3)
    w.rating_filter.setCurrentIndex(2)
    assert w.chips.count() == 2
    w.chips.reset("genre")
    assert w.genre_filter.currentIndex() == 0 and w.chips.count() == 1
```
- [ ] **Step 2-4:** implement, i18n fr/en, tests, run background complet.
- [ ] **Step 5:** captures offscreen de tous les onglets, review, CHANGELOG « Unreleased », commit `feat(ui): chips des filtres actifs + reset, i18n, captures`.

---

## 5. Self-review

1. **Spec coverage :** C1→Task 2, C2→Task 5, C3/C8→Task 5, C4→Task 4, C5→Task 4, C6/A1→Task 3, C7→Task 5, A2→Task 11, A3/A4/A5→Task 10+11, R1→Task 9, R2/R3→Task 8, API exploitées→Task 1+6+10. Tous les constats de la section 1 ont une tâche. ✔
2. **Placeholders :** chaque étape a du code ou des commandes exactes ; pas de « TBD ». ✔
3. **Cohérence des types :** `MediaPage` défini Task 1 et utilisé Tasks 5/7/8 ; `discover_page` Task 1 consommé Task 7 ; `browse_anime_page` Task 10 consommé Task 11 ; `DaemonError.status` requis par Task 1 et utilisé Task 7. ✔
4. **Non-régression :** `list()`/`search()`/`browse_anime()` signatures inchangées (callers listés Task 1) ; fallback 404 discover ; daemon non patché = comportement actuel. ✔
5. **Ordre :** Tasks 1→5 indépendantes du patch daemon (fonctionnent sur daemon actuel) ; Task 6 (patch) peut être fait en parallèle mais ne bloque pas 1-5 ni 7-12 (7 dégrade gracieusement). ✔

## 6. Vérification globale (à la fin de chaque tâche et en fin de plan)

- `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest -v -q` **en background** (`tools.process.start`, log `C:\Users\hz230\.vibe\tmp\pytest-v.log`) → tous verts.
- `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` → RC=0, captures revues, commitées.
- Patch daemon : `git apply --check` + `go build ./...` + `go test ./api/json/ -run Discover` sur arbre temporaire → OK avant commit.
- Un commit par tâche, tests verts avant chaque commit.
