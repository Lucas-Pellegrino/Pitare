# UI tabs Recherche & Catalogue — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rework the UI into two dedicated tabs — Recherche (TMDB search → media list → streams in a right detail panel) and Catalogue (TMDB official lists → card grid → fiche → saisons → épisodes → streams in the same right panel).

**Architecture:** Each tab is a QWidget in the existing QStackedWidget (`SearchTab`, reworked `CatalogueTab`), both sharing a new `MediaDetailPanel` (right side, internal navigation stack with back button). `ElementumClient` gains `list()`, `show()`, `season()`. Long calls (streams ~30 s) stay in QThreads. The top-bar search field is removed (search lives in the Recherche tab).

**Tech Stack:** Python 3.12, PySide6, requests, pytest; daemon Elementum JSON API on 127.0.0.1 only. Spec: `docs/superpowers/specs/2026-12-08-ui-tabs-search-catalogue-design.md`. Run tests with `py -3.12 -m pytest -q` from `C:\Users\hz230\dev\Pitare`.

---

### Task 1: ElementumClient — list(), show(), season()

**Files:**
- Modify: `pitare/daemon/client.py`
- Test: `tests/test_daemon_client.py`

- [ ] **Step 1: Write the failing tests** (append to `tests/test_daemon_client.py`):

```python
def test_list_movies_returns_media():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/movies/lists/popular")
        return make_response({"items": [
            {"type": "movie", "tmdb_id": 603, "title": "The Matrix", "year": 1999},
        ]})

    results = client_with(handler).list("movies", "popular")
    assert len(results) == 1
    assert results[0].title == "The Matrix"
    assert results[0].extra["tmdb_id"] == 603


def test_show_returns_details_with_seasons():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/shows/1399")
        return make_response({
            "type": "show", "tmdb_id": 1399, "title": "Game of Thrones",
            "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 10}],
            "number_of_seasons": 8,
        })

    show = client_with(handler).show(1399)
    assert show["title"] == "Game of Thrones"
    assert show["seasons"][0]["season_number"] == 1


def test_season_returns_episodes():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/shows/1399/seasons/1")
        return make_response({
            "season_number": 1, "name": "Season 1",
            "episodes": [{"tmdb_id": 62085, "season_number": 1, "episode_number": 1, "name": "Winter Is Coming"}],
        })

    season = client_with(handler).season(1399, 1)
    assert season["episodes"][0]["name"] == "Winter Is Coming"
```

- [ ] **Step 2:** Run `py -3.12 -m pytest -q tests/test_daemon_client.py` → 3 failures (AttributeError).
- [ ] **Step 3:** Add to `ElementumClient` in `pitare/daemon/client.py` (after `search()`):

```python
    def list(self, media_kind: str, list_name: str, genre: int | None = None, page: int = 1) -> list[TorrentResult]:
        """Listes TMDB : /api/movies/lists/{list} ou /api/shows/lists/{list}."""
        kind = "shows" if media_kind in ("show", "shows", "tv", "serie") else "movies"
        params: dict[str, Any] = {"page": int(page)}
        if genre:
            params["genre"] = int(genre)
        data = self._get(f"api/{kind}/lists/{quote(str(list_name), safe='')}", params=params, timeout=60.0)
        page_items = data.get("items", data.get("results", [])) if isinstance(data, dict) else data
        if not isinstance(page_items, list):
            raise DaemonError(f"format de reponse inattendu pour {kind}/lists/{list_name}")
        return [self._media_to_result(i) for i in page_items if isinstance(i, dict)]

    def show(self, tmdb_id: int) -> dict:
        """Fiche serie : GET /api/shows/{id} (details + resume des saisons)."""
        return self._get(f"api/shows/{int(tmdb_id)}", timeout=60.0)

    def season(self, tmdb_id: int, season_number: int) -> dict:
        """Saison avec ses episodes : GET /api/shows/{id}/seasons/{s}."""
        return self._get(f"api/shows/{int(tmdb_id)}/seasons/{int(season_number)}", timeout=60.0)
```

- [ ] **Step 4:** Run `py -3.12 -m pytest -q tests/test_daemon_client.py` → all pass.
- [ ] **Step 5:** Commit: `git add pitare/daemon/client.py tests/test_daemon_client.py && git commit -m "feat(daemon): client.list/show/season pour le catalogue (listes TMDB, saisons, episodes)"` (append the Generated-by footer).

---

### Task 2: MediaDetailPanel (right panel with navigation stack)

**Files:**
- Create: `pitare/ui/media_detail_panel.py`
- Create: `tests/test_ui_tabs.py`

- [ ] **Step 1: Write the failing test** (`tests/test_ui_tabs.py`):

```python
nimport os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pitare.daemon.client import ElementumClient, TorrentResult
from pitare.ui.media_detail_panel import MediaDetailPanel


class FakeSession:
    def __init__(self, routes):
        self.routes = routes

    def request(self, method, url, params=None, json=None, timeout=None):
        class Resp:
            status_code = 200
            def json(self):
                for suffix, payload in self_routes:
                    if url.endswith(suffix):
                        return payload
                raise AssertionError(url)
        self_routes = self.routes
        return Resp()


def test_panel_navigates_movie_to_streams():
    routes = [
        ("/api/movies/603/streams", [{"uri": "magnet:?xt=urn:btih:" + "a" * 40,
                                      "name": "The.Matrix.1999.1080p", "resolution": "1080p",
                                      "size_bytes": 2_000_000_000, "seeds": 100, "provider": "YTS",
                                      "info_hash": "a" * 40}]),
    ]
    client = ElementumClient(session=FakeSession(routes))
    panel = MediaDetailPanel(client)
    media = TorrentResult(title="The Matrix", uri="", media_type="movie", extra={"tmdb_id": 603})
    panel.show_media(media)
    assert panel.view == "streams"
    assert len(panel.streams) == 1
    assert panel.streams[0].title.startswith("The.Matrix")
```

- [ ] **Step 2:** Run `py -3.12 -m pytest -q tests/test_ui_tabs.py` → fails (module missing).
- [ ] **Step 3:** Create `pitare/ui/media_detail_panel.py` — a right panel (min 280 / max 340 px like `DetailsPanel`) with an internal navigation stack (`self._stack: list[tuple[str, object]]`, `self.view` in `{"empty","media","seasons","episodes","streams","loading","error"}`), a back button, and a `QListWidget` for list views:
  - `show_media(result)`: push `("media", result)`; if `media_type == "movie"` → load streams via a QThread worker (reuse the `_StreamsWorker` pattern from `main_window.py`, moved here); if show → `client.show(tmdb_id)` → render seasons list.
  - `open_season(season_number)`: push, `client.season()` → render episodes list.
  - `open_episode(season, episode)`: push, `client.streams(tmdb, "episode", s, e)` → render streams list.
  - Each stream row emits `play_requested(TorrentResult)` on click/double-click.
  - States: `empty` (placeholder label), `loading` ("Chargement…"), `error` (message + Réessayer button). Signals: `play_requested = Signal(object)`.
- [ ] **Step 4:** Run the test → pass; run full suite `py -3.12 -m pytest -q` → no regressions (3 pre-existing IPC failures remain).
- [ ] **Step 5:** Commit.

---

### Task 3: SearchTab + main_window wiring (top-bar search removed)

**Files:**
- Create: `pitare/ui/search_tab.py`
- Modify: `pitare/ui/main_window.py`
- Test: `tests/test_ui_tabs.py` (add search flow test)

- [ ] **Step 1:** Test: `SearchTab` with fake client session returning search items then streams; assert that selecting a result calls `panel.show_media` and the panel reaches `view == "streams"`.
- [ ] **Step 2:** Run → fails (no module).
- [ ] **Step 3:** Create `pitare/ui/search_tab.py`: horizontal layout — left column (search QLineEdit + button + results QTableWidget with HEADERS existing in main_window) 1 stretch, right `MediaDetailPanel`. Search runs `client.search(query)` (fast TMDB call, may stay synchronous but show "Recherche…" status); on row click → `panel.show_media(result)`. Emits `play_requested` upward.
- [ ] **Step 4:** In `main_window.py`: remove `self.search_input`/search button from the top bar (lines ~115-128), put `SearchTab` as stack page 0, `CatalogueTab` page 1; connect `search_tab.play_requested` → existing `_play(result)`; move `_show_streams`, `_StreamsWorker`, `_on_streams_done/failed` logic into the tab/panel (delete from main_window). Keep Downloads/History pages and mini-player untouched.
- [ ] **Step 5:** `py -3.12 -m pytest -q` green (except 3 pre-existing); smoke offscreen: instantiate MainWindow with fake client, switch tabs.
- [ ] **Step 6:** Commit.

---

### Task 4: CatalogueTab rework (TMDB lists grid + detail panel)

**Files:**
- Modify: `pitare/ui/catalogue.py`
- Test: `tests/test_ui_tabs.py` (add catalogue navigation test: list → card click → seasons → episode → streams)

- [ ] **Step 1:** Test: fake session routes `/api/movies/lists/popular`, `/api/shows/1399`, `/api/shows/1399/seasons/1`, `/api/shows/1399/seasons/1/episodes/1/streams`; drive `CatalogueTab`, assert final panel view is `streams` for the episode.
- [ ] **Step 2:** Run → fails.
- [ ] **Step 3:** Rework `catalogue.py`: keep `CARD_SIZE`/thumbnail loader and card grid; replace fixed `CATEGORIES` queries with a list selector: combo "Films populaires / Films top rated / Films à l'affiche / Séries populaires / Séries top rated / Séries à l'air" mapping to `client.list("movies"|"shows", list_name)`; keep quality/sort filters + pagination (PAGE_SIZE=24); card click → `panel.show_media(result)` instead of `CardDetailDialog`; layout = grid (stretch 1) + `MediaDetailPanel` (right). Delete `CardDetailDialog`.
- [ ] **Step 4:** Full suite green; offscreen smoke of the tab.
- [ ] **Step 5:** Commit.

---

### Task 5: i18n, screenshots, docs, final verification

**Files:**
- Modify: `pitare/i18n.py` (new keys: tab labels, "Retour", "Recherche…", "Saisons", "Épisodes", "Streams", "Réessayer")
- Modify: `scripts/capture_screenshots.py` stub API: add `/api/movies/lists/*`, `/api/shows/{id}`, `/api/shows/{id}/seasons/{s}`, episode streams routes; add captures for the two tabs.
- Modify: `README.md` (section Fonctionnalités: décrire les 2 onglets).
- Modify: `.gitignore` (add `.superpowers/`)

- [ ] **Step 1:** Add i18n keys (fr+en) and use them in the new widgets.
- [ ] **Step 2:** Extend the screenshot stub + add `13-search-tab.png`, `14-catalogue-tab.png`, `15-catalogue-show.png`; run `py -3.12 scripts/capture_screenshots.py` and eyeball the PNGs exist.
- [ ] **Step 3:** Full verification: `py -3.12 -m pytest -q` (expect 3 pre-existing IPC failures only), plus live check against the running daemon on 127.0.0.1:65220: `client.list("movies","popular")`, `client.show(1399)`, `client.season(1399,1)`, `client.streams(1399,"episode",1,1)` all return data.
- [ ] **Step 4:** Commit everything; push `main`.

---

## Self-review notes

- Spec coverage: Recherche tab (Task 3), Catalogue lists+grid (Task 4), two-panel navigation + saisons/épisodes drill-down (Tasks 2+4), client endpoints (Task 1), states/tests/screenshots (Task 5). No gaps.
- No placeholders; all file paths and commands concrete.
- Signatures consistent: `client.list(media_kind, list_name)`, `client.show(tmdb_id)`, `client.season(tmdb_id, season_number)`, `panel.show_media(result)`, `panel.view`, `panel.streams`.
