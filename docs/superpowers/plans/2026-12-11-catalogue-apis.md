# Exploitation des API catalogue Films/Séries (P1–P7) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> **NOTE session :** exécution **inline** (décision utilisateur), un commit par tâche, tests verts avant chaque commit, captures offscreen revues après chaque tâche UI.

**Goal:** Utiliser toutes les API du daemon Elementum/Burst déjà disponibles mais jamais appelées côté Python pour enrichir le catalogue Films/Séries : langue TMDB `fr`, listes `trending` + `by_genre` côté serveur + pagination `page`/`limit`, fiche film complète (`/movies/{id}` : cast, crew, tagline, vidéos, images), page acteur (`/people/{id}` + credits), charts Trakt publics, badges « vu »/progression et marquer vu (`/watched/{kind}`), bibliothèque daemon (`/library/...`).

**Architecture:** Couche client d'abord (`pitare/daemon/client.py` : attribut `lang` injecté dans toutes les requêtes GET `api/*`, + méthodes `movie`, `person`, `person_credits`, `genres`, `trakt`, `library_list/add/remove`, `mark_watched/unwatched`, `next_up`, params `page`/`year`/`limit` sur `search`/`list`), puis l'onglet Catalogue (listes trending/Trakt, filtres genre+année côté serveur, pagination serveur), puis la fiche détail (fiche film, tagline, bande-annonce, cast cliquable, page personne), puis le suivi (badges vu, marquer vu, bibliothèque daemon). Chaque tâche est commitable et testée indépendamment.

**Tech Stack:** Python 3.12 (`py -3.12`), PySide6 (Qt offscreen pour tests/captures), pytest, requests. Contrat daemon : `vendor/elementum/api/json/openapi.yaml` (lecture seule — `vendor/` n'est jamais édité).

**Règles AGENTS.md actives :** tests verts avant chaque commit ; un commit par sujet ; fichiers CRLF ; i18n fr+en pour toute nouvelle chaîne UI ; après toute modif de `pitare/ui/**` lancer `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` et review les captures ; pytest en **background** (`tools.process.start`, logs dans `C:\Users\hz230\.vibe\tmp\pytest-bg*.log`) — en foreground le process est tué à ~65 % ; ne jamais tuer de process python globalement ; client daemon 127.0.0.1 uniquement (déjà imposé par `ElementumClient.__init__`).

**Propositions couvertes :** P1 `lang` fr (Task 1) · P2 listes trending + by_genre serveur + pagination (Task 3) · P3 fiche film + vidéos (Task 4) · P4 page acteur (Task 5) · P5 charts Trakt (Task 3) · P6 badges vu + marquer vu (Task 6) · P7 bibliothèque daemon (Task 7) · finition i18n/captures/changelog (Task 8).

Points d'ancrage vérifiés (à re-lire avant édition) :
- `pitare/daemon/client.py` : `ElementumClient.__init__` ligne 322, `_request` ligne 347, `_get` 373, `search` 426, `list` 488, `show` 500, `season` 504, `_media_to_result` (staticmethod) 794.
- `pitare/app.py:133` : création du client. `pitare/ui/main_window.py:992-995` : `set_language` appliqué au changement de langue.
- `pitare/ui/catalogue.py` : `LISTS_BY_KIND` ~ligne 30, `PAGE_SIZE = 24`, `reload()`, `_filtered()`, `_render_page()`, pager prev/next.
- `pitare/ui/media_detail_page.py` : signaux lignes 81-85, `show_media` 265, `_populate_header` 589, `_render` 656, `_on_list_context_menu` 813, `_mark_episode` 841.
- `pitare/ui/thumbnails.py:165` : `compose_card(poster, title, quality, accent="#4F46E5", progress=-1.0)` — `progress` existe déjà.
- `pitare/i18n.py` : `STRINGS` (sections fr puis en), `tr`, `set_language`/`get_language` 783-788. `Settings.language` = "fr" (`config.py:33`).
- Tests : `tests/test_daemon_client.py` (helpers `make_response`/`FakeSession`/`client_with`), `tests/test_ui_catalogue.py`.

---

### Task 1: Client daemon — langue TMDB `lang` (P1)

**Files:**
- Modify: `pitare/daemon/client.py`
- Modify: `pitare/app.py`
- Modify: `pitare/ui/main_window.py`
- Test: `tests/test_daemon_client.py`

- [ ] **Step 1: Write the failing tests** (append to `tests/test_daemon_client.py`)

```python
def test_lang_injected_on_api_get_when_set():
    seen = {}

    def handler(method, url, params=None, payload=None):
        seen.update(params or {})
        return make_response({"items": []})

    c = client_with(handler)
    c.set_lang("fr")
    c.search("matrix", "movie")
    assert seen.get("lang") == "fr"


def test_lang_not_sent_by_default_and_not_on_post_or_non_api():
    seen = []

    def handler(method, url, params=None, payload=None):
        seen.append((method, url, dict(params or {})))
        return make_response({"items": []} if "search" in url else {})

    c = client_with(handler)
    c.search("matrix", "movie")
    assert "lang" not in seen[-1][2]
    c.set_lang("en")
    c._post("api/watched/movie", {"tmdb_id": 1})
    assert "lang" not in seen[-1][2]  # POST non concerné
    c._get("status")
    assert "lang" not in seen[-1][2]  # hors prefixe api/ non concerné
    c.search("matrix", "movie", page=2)
    assert seen[-1][2]["lang"] == "en" and seen[-1][2]["page"] == 2
```

- [ ] **Step 2: Run to verify they fail**

Run (background): `tools.process.start` → `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_daemon_client.py -q` ; Expected: FAIL (`set_lang` / `page` inexistants).

- [ ] **Step 3: Implement** in `pitare/daemon/client.py`

```python
# __init__ : ajouter le parametre lang (apres session: requests.Session | None = None,)
        lang: str = "",
    ) -> None:
        ...
        self.lang = lang or ""

    def set_lang(self, lang: str) -> None:
        """Langue TMDB envoyee en param `lang` sur toutes les requetes GET api/*
        (titres, synopsis, genres localises ; images/videos demandees d'abord dans
        cette langue). Chaîne vide = langue par defaut du daemon."""
        self.lang = (lang or "").strip()[:8]
```

Dans `_request`, juste avant `resp = self._session.request(...)` :

```python
        if method == "GET" and self.lang and path.startswith("api/"):
            params = dict(params or {})
            params.setdefault("lang", self.lang)
```

Dans `search`, ajouter `page: int = 1` à la signature et `params={"query": query, "type": api_type, "page": int(page)}`.

- [ ] **Step 4: Wire la langue UI** — `pitare/app.py:133` :

```python
    client = ElementumClient(
        host=settings.daemon_host,
        port=settings.daemon_port,
        api_prefix=settings.api_prefix,
        lang=settings.language,
    )
```

`pitare/ui/main_window.py` (~ligne 992, là où `set_language(self.settings.language)` est réappliqué au changement) : ajouter `self.client.set_lang(self.settings.language)`.

- [ ] **Step 5: Run tests**

`QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_daemon_client.py tests/test_config.py -q` → PASS.

- [ ] **Step 6: Commit**

```bash
git add pitare/daemon/client.py pitare/app.py pitare/ui/main_window.py tests/test_daemon_client.py
git commit -m "feat(client): param lang TMDB (fr/en selon langue UI) injecte sur tous les GET api/*, + page sur /api/search"
```

---

### Task 2: Client daemon — nouvelles méthodes (fondation P2–P7)

**Files:**
- Modify: `pitare/daemon/client.py` (ajouter après `season()`, ~ligne 506)
- Test: `tests/test_daemon_client.py`

- [ ] **Step 1: Failing tests** (append) — un test par méthode, via `FakeSession` qui enregistre `(method, url, params, payload)` :

```python
def test_movie_detail_path():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/movies/603")
        return make_response({"tmdb_id": 603, "runtime": 136})
    assert client_with(handler).movie(603)["runtime"] == 136

def test_person_and_credits_paths():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/people/6384" + ("/credits" if "credits" in url else ""))
        return make_response({"movies": [], "shows": []})
    c = client_with(handler)
    c.person(6384); c.person_credits(6384)

def test_genres_kind_mapping():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/shows/genres")
        return make_response([{"id": 18, "name": "Drame"}])
    assert client_with(handler).genres("shows") == [{"id": 18, "name": "Drame"}]

def test_trakt_chart_maps_media_items():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/trakt/movies/lists/trending")
        assert params["page"] == 2
        return make_response({"items": [{"type": "movie", "tmdb_id": 603, "title": "Matrix", "year": 1999,
                                         "overview": "", "poster": None, "backdrop": None, "rating": 8.2, "genres": []}]})
    out = client_with(handler).trakt("movies", "trending", page=2)
    assert out[0].title == "Matrix" and out[0].extra["tmdb_id"] == 603 and out[0].media_type == "movie"

def test_library_list_add_remove():
    calls = []
    def handler(method, url, params=None, payload=None):
        calls.append((method, url, payload))
        return make_response({"items": []}, status=204 if method in ("POST", "DELETE") else 200)
    c = client_with(handler)
    c.library_list("shows")
    c.library_add("movies", 603)
    c.library_remove("movies", 603)
    assert calls[0][1].endswith("/api/library/shows")
    assert calls[1] == ("POST", calls[1][1], None) and calls[1][1].endswith("/api/library/movies/603")
    assert calls[2][0] == "DELETE" and calls[2][1].endswith("/api/library/movies/603")

def test_mark_watched_unwatched_payload():
    calls = []
    def handler(method, url, params=None, payload=None):
        calls.append((method, url, payload))
        return make_response({}, status=204)
    c = client_with(handler)
    c.mark_watched("episode", 1396, season=2, episode=5)
    c.mark_unwatched("movie", 603)
    assert calls[0] == ("POST", calls[0][1], {"tmdb_id": 1396, "season": 2, "episode": 5})
    assert calls[0][1].endswith("/api/watched/episode")
    assert calls[1][0] == "DELETE" and calls[1][1].endswith("/api/watched/movie") and calls[1][2] == {"tmdb_id": 603}

def test_list_supports_year_and_limit():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/movies/lists/by_genre")
        assert params["genre"] == 28 and params["year"] == 2013 and params["limit"] == 100 and params["page"] == 3
        return make_response({"items": []})
    client_with(handler).list("movies", "by_genre", genre=28, year=2013, page=3, limit=100)
```

- [ ] **Step 2: Run → FAIL** (méthodes inexistantes).

- [ ] **Step 3: Implement** — ajouter dans `ElementumClient` après `season()` :

```python
    def movie(self, tmdb_id: int) -> dict:
        """Fiche film : GET /api/movies/{id} (details + cast/crew/videos/images comme les shows)."""
        return self._get(f"api/movies/{int(tmdb_id)}", timeout=60.0)

    def person(self, tmdb_id: int) -> dict:
        """Fiche acteur : GET /api/people/{id}."""
        return self._get(f"api/people/{int(tmdb_id)}", timeout=60.0)

    def person_credits(self, tmdb_id: int) -> dict:
        """Filmographie : GET /api/people/{id}/credits -> {"movies": [MediaItem...], "shows": [...]}."""
        return self._get(f"api/people/{int(tmdb_id)}/credits", timeout=60.0)

    def genres(self, media_kind: str) -> list[dict]:
        """Genres TMDB localises (param lang) : /api/movies/genres ou /api/shows/genres."""
        kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
        data = self._get(f"api/{kind}/genres", timeout=30.0)
        return [g for g in data if isinstance(g, dict)] if isinstance(data, list) else []

    def trakt(self, media_kind: str, chart: str, page: int = 1) -> list[TorrentResult]:
        """Chart Trakt public (sans compte) : /api/trakt/{movies|shows}/lists/{trending|popular|anticipated|watched|played}."""
        kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
        data = self._get(f"api/trakt/{kind}/lists/{quote(str(chart), safe='')}", params={"page": int(page)}, timeout=60.0)
        items = data.get("items", data.get("results", [])) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise DaemonError(f"format de reponse inattendu pour trakt/{kind}/lists/{chart}")
        return [self._media_to_result(i) for i in items if isinstance(i, dict)]

    def library_list(self, media_kind: str, page: int = 1) -> list[TorrentResult]:
        """Bibliothèque Elementum : /api/library/movies ou /api/library/shows."""
        kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
        data = self._get(f"api/library/{kind}", params={"page": int(page)}, timeout=60.0)
        items = data.get("items", data.get("results", [])) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise DaemonError(f"format de reponse inattendu pour library/{kind}")
        return [self._media_to_result(i) for i in items if isinstance(i, dict)]

    def library_add(self, media_kind: str, tmdb_id: int) -> None:
        kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
        self._post(f"api/library/{kind}/{int(tmdb_id)}")

    def library_remove(self, media_kind: str, tmdb_id: int) -> None:
        kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
        self._delete(f"api/library/{kind}/{int(tmdb_id)}")

    def mark_watched(self, kind: str, tmdb_id: int, season: int | None = None, episode: int | None = None) -> None:
        """POST /api/watched/{movie|show|season|episode} — kind 'season' exige season, 'episode' exige season+episode."""
        payload: dict[str, Any] = {"tmdb_id": int(tmdb_id)}
        if season is not None:
            payload["season"] = int(season)
        if episode is not None:
            payload["episode"] = int(episode)
        self._post(f"api/watched/{quote(str(kind), safe='')}", payload=payload)

    def mark_unwatched(self, kind: str, tmdb_id: int, season: int | None = None, episode: int | None = None) -> None:
        """DELETE /api/watched/{kind} avec le meme body."""
        payload: dict[str, Any] = {"tmdb_id": int(tmdb_id)}
        if season is not None:
            payload["season"] = int(season)
        if episode is not None:
            payload["episode"] = int(episode)
        self._delete(f"api/watched/{quote(str(kind), safe='')}", params=None, ) if False else self._request("DELETE", f"api/watched/{quote(str(kind), safe='')}", payload=payload)

    def next_up(self, page: int = 1) -> list[dict]:
        """GET /api/tracker/shows/progress — 'next up' par série. Leve DaemonError(409) sans tracker."""
        data = self._get("api/tracker/shows/progress", params={"page": int(page)}, timeout=60.0)
        items = data.get("items", data.get("results", [])) if isinstance(data, dict) else data
        return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []
```

Note : `_delete` n'accepte pas de body → `mark_unwatched` passe par `self._request("DELETE", path, payload=payload)` (écrire proprement, sans la branche `if False` ci-dessus — c'était un raccourci de plan, le code final est `self._request("DELETE", f"api/watched/{quote(str(kind), safe='')}", payload=payload)`).

Modifier `list()` : signature `def list(self, media_kind: str, list_name: str, genre: int | None = None, year: int | None = None, page: int = 1, limit: int | None = None)` et params :

```python
        params: dict[str, Any] = {"page": int(page)}
        if genre:
            params["genre"] = int(genre)
        if year:
            params["year"] = int(year)
        if limit:
            params["limit"] = int(limit)
```

- [ ] **Step 4: Run tests** → PASS. Commit : `feat(client): movie/person/person_credits/genres/trakt/library/watched/next_up + params year/limit sur list()`.

---

### Task 3: Onglet Catalogue — trending, filtres serveur by_genre, pagination serveur, charts Trakt (P2 + P5)

**Files:**
- Modify: `pitare/ui/catalogue.py`
- Modify: `pitare/i18n.py` (nouvelles clés)
- Test: `tests/test_ui_catalogue.py`

- [ ] **Step 1: Failing tests** — avec un faux client enregistrant les appels (pattern existant dans `test_ui_catalogue.py`, à lire) :
  - `trending` présent dans les deux combos de listes.
  - sélection genre=28 + année=2013 → appel `list("movies", "by_genre", genre=28, year=2013, ...)` (pas de filtrage local).
  - entrée `trakt:trending` → appel `client.trakt("movies", "trending", page=...)`.
  - `next_btn` en dernière page client non épuisée → fetch page serveur suivante et append (compteur augmente).

- [ ] **Step 2: Run → FAIL.**

- [ ] **Step 3: Implement** dans `pitare/ui/catalogue.py` :

```python
LISTS_BY_KIND = {
    "movies": [
        ("catalog.list.movies.popular", "popular"),
        ("catalog.list.movies.trending", "trending"),
        ("catalog.list.movies.top_rated", "top_rated"),
        ("catalog.list.movies.now_playing", "now_playing"),
        ("catalog.list.movies.upcoming", "upcoming"),
        ("catalog.list.movies.trakt_trending", "trakt:trending"),
        ("catalog.list.movies.trakt_anticipated", "trakt:anticipated"),
    ],
    "shows": [
        ("catalog.list.shows.popular", "popular"),
        ("catalog.list.shows.trending", "trending"),
        ("catalog.list.shows.top_rated", "top_rated"),
        ("catalog.list.shows.on_the_air", "on_the_air"),
        ("catalog.list.shows.trakt_trending", "trakt:trending"),
        ("catalog.list.shows.trakt_watched", "trakt:watched"),
    ],
}

SERVER_PAGE_LIMIT = 100  # limit param envoyé au daemon (PageParam/LimitParam)
```

État : ajouter `self.server_page = 0` et `self.server_exhausted = False` dans `__init__`. `reload()` :

```python
    def reload(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self.page = 0
        self.server_page = 0
        self.server_exhausted = False
        self.all_results = []
        self._load_server_page(first=True)

    def _current_entry(self) -> tuple[str, str]:
        return LISTS_BY_KIND[self.kind][self.list_filter.currentIndex()]

    def _load_server_page(self, first: bool = False) -> None:
        _, list_name = self._current_entry()
        genre_id = self.genre_filter.currentData()
        year_txt = self.year_filter.text().strip()
        try:
            year = int(year_txt) if year_txt else None
        except ValueError:
            year = None
        if list_name.startswith("trakt:"):
            chart = list_name.split(":", 1)[1]
            kind = "shows" if self.kind == "shows" else "movies"
            fn = lambda: self.client.trakt(kind, chart, page=self.server_page + 1)
        elif genre_id is not None or year is not None:
            fn = lambda: self.client.list(self.kind, "by_genre", genre=genre_id, year=year,
                                         page=self.server_page + 1, limit=SERVER_PAGE_LIMIT)
        else:
            fn = lambda: self.client.list(self.kind, list_name, page=self.server_page + 1, limit=SERVER_PAGE_LIMIT)
        self.grid.clear()
        self._thumb_items.clear()
        self.count_label.setText(tr("catalog.loading"))
        self.list_filter.setEnabled(False)
        worker = _ListWorker(fn)
        worker.done.connect(lambda results, first=first: self._on_server_page(results, first))
        worker.failed.connect(self._on_list_failed)
        self._worker = worker
        worker.start()

    def _on_server_page(self, results: list, first: bool) -> None:
        self._release_worker()
        self.server_page += 1
        if len(results) < SERVER_PAGE_LIMIT:
            self.server_exhausted = True
        if first:
            self.all_results = list(results)
        else:
            self.all_results += list(results)
        self._loaded = True
        self.list_filter.setEnabled(True)
        self._render_page()
```

`_filtered()` : retirer les filtres genre/year (maintenant serveur) ; garder qualité + note. `_next_page()` :

```python
    def _next_page(self) -> None:
        items = self._filtered()
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        if self.page < pages - 1:
            self.page += 1
            self._render_page()
        elif not self.server_exhausted:
            self._load_server_page()  # charge la page serveur suivante, puis re-render
```

Changement de filtre genre/year/list → `reload()` (connecter `genre_filter.currentIndexChanged` et `year_filter.textChanged` sur `reload` au lieu de `_render_page`) ; qualité/note/sort restent sur `_render_page`.

- [ ] **Step 4: i18n** — clés fr/en dans `pitare/i18n.py` : `catalog.list.movies.trending`, `catalog.list.shows.trending`, `catalog.list.movies.trakt_trending` ("Tendances Trakt"), `catalog.list.movies.trakt_anticipated` ("Attendus (Trakt)"), `catalog.list.shows.trakt_trending`, `catalog.list.shows.trakt_watched` ("Les plus vus (Trakt)") + équivalents anglais.
- [ ] **Step 5: Tests PASS** (`tests/test_ui_catalogue.py`), puis captures : `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py`, review `docs/screenshots/*.png`.
- [ ] **Step 6: Commit** : `feat(catalogue): listes trending + Trakt, filtres genre/année côté serveur (by_genre), pagination serveur (page/limit)`.

---

### Task 4: Fiche film complète + tagline + bande-annonce + cast cliquable (P3)

**Files:**
- Modify: `pitare/ui/media_detail_page.py`
- Modify: `pitare/i18n.py`
- Test: `tests/test_ui_tabs.py` (ou nouveau `tests/test_ui_media_detail.py`)

- [ ] **Step 1: Failing tests** — fake client avec `movie()`/`show()` ; ouvrir un film → assert que `client.movie(tmdb_id)` est appelé et que le header affiche runtime/tagline ; vidéo YouTube Trailer → bouton bande-annonce visible ; clic chip cast → signal `person_requested` émis avec le tmdb_id de l'acteur.

- [ ] **Step 2: Run → FAIL.**

- [ ] **Step 3: Implement** :
  - Nouveau signal : `person_requested = Signal(int)` (à côté des signaux ligne 81-85).
  - Dans `show_media` (~ligne 265) : déterminer le kind (`"show"` si extra anime/saisons ou media_type show, sinon `"movie"`) ; pour un film avec tmdb_id > 0, lancer un fetch combiné :

```python
            if kind == "movie" and tmdb_id:
                self._start_fetch("movie_detail", lambda: self.client.movie(tmdb_id))
            else:
                self._start_fetch("seasons", lambda: self.client.show(tmdb_id))
```

  - Dans `_on_fetch_done` / `_render` branche `"media"` : fusionner le payload detail dans `extra` pour les clés `tagline, runtime, release_date, cast, crew, videos, images, external_ids, genres, status, number_of_seasons, episode_runtime, overview, rating, year` (comme fait déjà pour `show` dans la branche `seasons`, lignes ~700-702) avant `_populate_header(extra)`.
  - `_populate_header` : tagline sous le meta (`self.tagline_label`, nouveau QLabel `#subtitle` créé dans le hero à côté de `meta_label`) ; cast → chips cliquables : remplacer `self.cast_label` texte par une rangée de `QPushButton` `objectName="chip"` émettant `self.person_requested.emit(int(m.get("tmdb_id") or 0))` au clic (garder les 6 premiers) ; bande-annonce : premier élément de `extra["videos"]` avec `site == "YouTube"` et `type == "Trailer"` → `QPushButton(tr("detail.trailer"))` dans la barre d'actions du hero, clic → `QDesktopServices.openUrl(QUrl(f"https://www.youtube.com/watch?v={key}"))`.
- [ ] **Step 4: i18n** fr/en : `detail.trailer`, `detail.cast` existe déjà, `detail.tagline` non nécessaire (label visuel).
- [ ] **Step 5: Tests PASS + captures offscreen revues.**
- [ ] **Step 6: Commit** : `feat(detail): fiche film via /api/movies/{id} (runtime, tagline, cast cliquable, bande-annonce YouTube)`.

---

### Task 5: Page personne (filmographie) (P4)

**Files:**
- Modify: `pitare/ui/media_detail_page.py`
- Modify: `pitare/ui/main_window.py` (connecter `person_requested`)
- Modify: `pitare/i18n.py`
- Test: `tests/test_ui_tabs.py`

- [ ] **Step 1: Failing tests** — `show_person(6384)` appelle `client.person` + `client.person_credits`, affiche le nom, et la grille contient les `movies` + `shows` (cards cliquables → `show_media`).
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement** :
  - `def show_person(self, tmdb_id: int) -> None:` — empile `("person", tmdb_id)` sur `self._stack`, `_set_view("person")`, lance un fetch combiné `lambda: {"person": self.client.person(tmdb_id), "credits": self.client.person_credits(tmdb_id)}`.
  - Branche `"person"` dans `_render` : header = name + known_for_department + birthday/place_of_birth + biography (overview_label) + profile image (ThumbnailLoader avec `profile` URL) ; body = `CarouselList` de cards pour `credits["movies"] + credits["shows"]` via `ElementumClient._media_to_result(item)` (staticmethod public) ; clic card → `self.show_media(result)`.
  - `back()` dépile normalement (la pile gère déjà).
  - `main_window.py` : connecter `self.detail_page.person_requested.connect(self.detail_page.show_person)` (ou via `_show_detail` existant).
- [ ] **Step 4: i18n** fr/en : `person.credits` ("Films et séries"), `person.born` ("Né(e) le {date} à {place}").
- [ ] **Step 5: Tests PASS + captures.** Commit : `feat(detail): page acteur (people/{id} + credits) avec filmographie cliquable depuis le cast`.

---

### Task 6: Badges « vu »/progression + marquer vu (daemon) (P6)

**Files:**
- Modify: `pitare/ui/thumbnails.py` (`compose_card` gagne `watched: bool = False`)
- Modify: `pitare/ui/catalogue.py` + `pitare/ui/search_tab.py` (passer `watched`/`progress` depuis `extra`)
- Modify: `pitare/ui/media_detail_page.py` (menu contextuel saison/épisode → `client.mark_watched`/`mark_unwatched`)
- Modify: `pitare/i18n.py`
- Test: `tests/test_ui_thumbnails.py`, `tests/test_ui_tabs.py`

- [ ] **Step 1: Failing tests** — `compose_card(..., watched=True)` dessine un badge « Vu » ; `_filtered`/rendu catalogue passe `extra.watched` ; `_on_list_context_menu` sur un épisode avec tmdb_id > 0 appelle `client.mark_watched("episode", tmdb_id, season, episode)`.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement** :
  - `compose_card(..., progress=-1.0, watched=False)` : si `watched`, badge « ✓ Vu » en haut à droite de la carte (pilule sombre translucide, cohérent avec le chip qualité).
  - Dans `_render_page` (catalogue) et les grilles de `search_tab` : `compose_card(pix, r.title, r.quality, progress=float(r.extra.get("progress") or -1.0), watched=bool(r.extra.get("watched")))`.
  - `_on_list_context_menu` : en plus du marquage local existant, si `tmdb_id > 0` appeler `self.client.mark_watched("episode", tmdb_id, season, episode)` / `mark_unwatched` dans un `_DetailWorker` (thread existant) puis `self._render()` ; idem pour une saison (view `seasons`, kind `"season"`) et pour le média lui-même (movie/show) via un bouton dans le hero « Marquer vu ».
- [ ] **Step 4: i18n** fr/en : `episode.ctx.mark_watched_daemon` non nécessaire (réutiliser `episode.ctx.mark_watched`), `detail.mark_watched` ("Marquer comme vu"), `badge.watched` ("Vu").
- [ ] **Step 5: Tests PASS + captures.** Commit : `feat(watched): badges vu/progression sur les cartes + marquage vu daemon (episode/saison/media)`.

---

### Task 7: Bibliothèque daemon (P7)

**Files:**
- Modify: `pitare/ui/media_detail_page.py` (bouton bibliothèque dans le hero)
- Modify: `pitare/ui/thumbnails.py` (badge bibliothèque sur la carte si `extra.in_library`)
- Modify: `pitare/i18n.py`
- Test: `tests/test_ui_tabs.py`

- [ ] **Step 1: Failing tests** — fiche média avec `extra.in_library == False` → bouton « Ajouter à la bibliothèque » ; clic → `client.library_add(kind, tmdb_id)` et libellé bascule ; `in_library == True` → « Retirer de la bibliothèque » → `library_remove` ; carte avec `in_library` → badge.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement** — bouton dans la barre d'actions du hero (`_update_library_buttons` existe déjà ligne 540 pour la lib locale : y ajouter le toggle daemon à côté, ou nouveau bouton dédié), kind = `"shows"` si série sinon `"movies"` ; `compose_card(..., in_library=...)` badge « Bib. ».
- [ ] **Step 4: i18n** fr/en : `detail.add_to_library`, `detail.remove_from_library`, `badge.library`.
- [ ] **Step 5: Tests PASS + captures.** Commit : `feat(library): synchro bibliothèque daemon (/api/library) depuis la fiche + badge carte`.

---

### Task 8: Finition — i18n complet, captures, CHANGELOG, suite complète

**Files:**
- Modify: `pitare/i18n.py` (vérifier que TOUTES les nouvelles clés ont fr+en — test `test_i18n.py` couvre normalement l'égalité des clés)
- Modify: `CHANGELOG.md` (entrée « Unreleased » listant P1–P7)
- Modify: `docs/screenshots/*.png` (régénérées)
- Test: suite complète

- [ ] **Step 1:** `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest -q` en background → 0 échec (357+ tests existants + nouveaux).
- [ ] **Step 2:** `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` → review de chaque capture modifiée.
- [ ] **Step 3:** CHANGELOG + commit final `docs: changelog + captures catalogue enrichi`.

---

## Self-review (fait à la rédaction)

- Couverture : P1→Task 1, P2→Task 3, P3→Task 4, P4→Task 5, P5→Task 3, P6→Task 6, P7→Task 7, finition→Task 8. Aucune proposition sans tâche.
- Pas de placeholder : chaque étape a son code ou sa commande exacte ; le seul raccourci (`if False` dans `mark_unwatched`) est explicitement corrigé dans la note juste après.
- Cohérence des signatures : `set_lang`, `search(query, media_type=None, page=1)`, `list(media_kind, list_name, genre=None, year=None, page=1, limit=None)`, `trakt(media_kind, chart, page=1)`, `mark_watched(kind, tmdb_id, season=None, episode=None)` — utilisées telles quelles dans les tâches UI.
- `vendor/elementum/` jamais modifié ; toutes les lecture du contrat via `openapi.yaml`.
