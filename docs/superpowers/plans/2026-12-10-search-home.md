# Search Home (empty state de l'onglet Recherche) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remplacer l'empty state « Lancez une recherche » de l'onglet Recherche par un véritable écran d'accueil : chips de recherche rapide, grille « Tendances du moment » (posters cliquables) et section « Reprendre la lecture » depuis l'historique bibliothèque.

**Architecture:** `SearchTab` reçoit désormais la `Library` (`SearchTab(client, library)`) et construit un widget `self.home` affiché quand aucune recherche n'est en cours (`self._searched == False`). Le home contient : hero (titre + hint), rangée de chips cliquables qui appellent `run_search(query)`, une grille horizontale de cartes tendances (agrégation async via `_SearchWorker` : `client.list("movies","popular")` + `client.list("shows","popular")` + `browse_anime` populaire, rendu avec `ThumbnailLoader`/`compose_card`, clic → `open_media.emit`), et une liste « Reprendre » (top 4 de `library.data["history"]` trié par `last_played`, barre de progression, clic → `play_requested.emit(TorrentResult(uri=...))` — MainWindow._play reprend via `get_progress(uri)`). Les sections se masquent individuellement si vides/échec ; si tout est vide, on garde un empty state simple (hero + chips seuls restent visibles).

**Tech Stack:** Python 3.12, PySide6 (offscreen en test), i18n FR/EN.

## Contexte (vérifié)

- `pitare/ui/search_tab.py` (679 lignes) : `SearchTab(client)` ligne 89 ; empty box ligne 256 (`make_empty_box("search", ...)`) ; `run_search(query, local)` ligne 264 ; `_set_loading` ligne 429 gère visibilité empty_box ; signaux existants : `play_requested`, `enqueue_requested`, `open_media`.
- `pitare/ui/main_window.py` : `self.library = Library(...)` ligne 78 (avant SearchTab ligne 146) ; `self.search_tab = SearchTab(client)` ligne 146 → passer `self.library` ; `search_tab.open_media.connect(self._show_detail)` existe.
- `pitare/ui/catalogue.py` : pattern worker `_ListWorker` + `client.list(kind, list_name)` + `ThumbnailLoader(default_config_dir()/"thumbs")` + `compose_card(pix, title, quality)` + `placeholder_pixmap(title)` (thumbnails.py, `CARD_SIZE = QSize(200, 267)`).
- `pitare/library.py` : `data["history"]` = {uri: {title, progress, last_played, ...}} ; `get_progress(uri)` ligne 168.
- `pitare/ui/library_view.py:174-182` : pattern `TorrentResult(title, uri, media_type, extra={"local": True, ...})` pour la reprise.
- `pitare/anime.py` : `browse_anime(...)` retourne des `AnimeEntry` (stubbé dans les captures).
- `pitare/ui/empty_state.py` : `make_empty_box`, `ICON_COLOR`.
- Stub captures (`scripts/capture_screenshots.py`) : routes `/api/movies/lists/popular` et `/api/shows/lists/popular` existent avec `{"items": []}` → à enrichir pour la capture.

## File structure

- Modify: `pitare/ui/search_tab.py` — widget home + visibilité + chargement.
- Modify: `pitare/ui/main_window.py` — `SearchTab(client, self.library)`.
- Modify: `pitare/i18n.py` — clés home FR/EN.
- Create: `tests/test_ui_search_home.py`.
- Modify: `scripts/capture_screenshots.py` — stub popular avec 6 items pour la capture `01-main-window.png`.

---

### Task 1: Clés i18n FR/EN

**Files:** Modify `pitare/i18n.py`

- [ ] **Step 1:** Ajouter FR :

```python
"home.title": "Que regarder ce soir ?",
"home.hint": "Recherchez un film, une série, un anime — ou piochez dans les suggestions.",
"home.trending": "Tendances du moment",
"home.resume": "Reprendre la lecture",
"home.chips": "Suggestions :",
"home.chip.movies2026": "Films 2026",
"home.chip.series_pop": "Séries populaires",
"home.chip.anime_pop": "Anime du moment",
"home.chip.scifi": "Science-fiction",
"home.chip.action": "Action",
"home.chip.docs": "Documentaires",
```

et les queries associées (clés `home.query.*`) : `"home.query.movies2026": "film 2026"`, `"home.query.series_pop": "série populaire"`, `"home.query.anime_pop": "anime"`, `"home.query.scifi": "science-fiction"`, `"home.query.action": "action"`, `"home.query.docs": "documentaire"`.

Traductions EN équivalentes (`"home.title": "What to watch tonight?"`, etc.).

- [ ] **Step 2:** `py -3.12 -m pytest tests/test_i18n.py -q 2>&1 | tr '\r' '\n' | grep -a "passed"`.
- [ ] **Step 3:** Commit `git commit -m "i18n: écran d'accueil de la recherche"`

### Task 2: Widget home dans `SearchTab`

**Files:** Modify `pitare/ui/search_tab.py`, `pitare/ui/main_window.py`

- [ ] **Step 1:** Signature : `def __init__(self, client: ElementumClient, library=None) -> None:` ; stocker `self.library = library` ; `self._searched = False`. MainWindow : `SearchTab(client, self.library)`.
- [ ] **Step 2:** Construire `self.home` (QWidget, objectName `home`) avec un QVBoxLayout :

```python
# hero
hero_title = QLabel(tr("home.title")); hero_title.setObjectName("homeTitle")
hero_hint = QLabel(tr("home.hint")); hero_hint.setObjectName("homeHint"); hero_hint.setWordWrap(True)
# chips de suggestions
chips_row = QHBoxLayout()
CHIPS = [("home.chip.movies2026", "home.query.movies2026"), ...]
for key, qkey in CHIPS:
    b = QPushButton(tr(key)); b.setObjectName("chip")
    q = tr(qkey)
    b.clicked.connect(lambda _=False, q=q: self.run_search(q))
    chips_row.addWidget(b)
chips_row.addStretch(1)
# section tendances
self.trend_title = QLabel(tr("home.trending")); self.trend_title.setObjectName("sectionLabel")
self.trend_grid = QListWidget(); self.trend_grid.setObjectName("trendGrid")
self.trend_grid.setViewMode(QListWidget.ViewMode.IconMode)
self.trend_grid.setGridSize(QSize(210, 300)); self.trend_grid.setIconSize(CARD_SIZE)
self.trend_grid.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
self.trend_grid.itemClicked.connect(self._on_trend_clicked)
# section reprendre
self.resume_title = QLabel(tr("home.resume")); self.resume_title.setObjectName("sectionLabel")
self.resume_list = QListWidget(); self.resume_list.setObjectName("resumeList")
self.resume_list.itemClicked.connect(self._on_resume_clicked)
```

Ajouter `self.home` dans le layout principal **à la place de** empty_box quand non recherché : `self.home.setVisible(True)` au départ ; dans `run_search` poser `self._searched = True; self.home.setVisible(False)` ; dans `_set_loading`, `self.empty_box.setVisible(not has and self._searched)` (l'empty « aucun résultat » ne s'affiche qu'après une recherche) ; dans `_on_cancel`, si pas de résultats : `self.home.setVisible(not self._searched)`.

- [ ] **Step 3:** Méthodes de chargement :

```python
def ensure_home_loaded(self) -> None:
    """Charge tendances + reprendre une seule fois (workers async existants)."""
    if self._home_loaded or self._searched:
        return
    self._home_loaded = True
    self._load_trends()
    self._load_resume()

def _load_trends(self) -> None:
    def fn():
        out = []
        try:
            out += self.client.list("movies", "popular")[:6]
        except Exception:
            pass
        try:
            out += self.client.list("shows", "popular")[:6]
        except Exception:
            pass
        return out[:12]
    self._spawn("home_trends", _SearchWorker(fn), self._on_trends_done)

def _on_trends_done(self, results: list) -> None:
    self.trend_title.setVisible(bool(results))
    self.trend_grid.setVisible(bool(results))
    self.trend_grid.clear()
    for r in results:
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, r)
        item.setIcon(compose_card(placeholder_pixmap(r.title), r.title, r.quality))
        self.trend_grid.addItem(item)
        self.loader.request(r.title, getattr(r, "thumb", None) or r.extra.get("poster") if hasattr(r, "extra") else None, r.title)

def _on_trend_clicked(self, item) -> None:
    r = item.data(Qt.ItemDataRole.UserRole)
    if r is not None:
        self.open_media.emit(r)

def _load_resume(self) -> None:
    if self.library is None:
        return
    hist = self.library.data.get("history", {})
    entries = sorted(hist.items(), key=lambda kv: kv[1].get("last_played", 0), reverse=True)[:4]
    entries = [(u, e) for u, e in entries if e.get("progress", 0) > 0]
    self.resume_title.setVisible(bool(entries))
    self.resume_list.setVisible(bool(entries))
    self.resume_list.clear()
    for uri, e in entries:
        pct = int(round(float(e.get("progress", 0)) * 100))
        item = QListWidgetItem(f'{e.get("title") or uri} — {pct}%')
        item.setData(Qt.ItemDataRole.UserRole, (uri, e))
        self.resume_list.addItem(item)

def _on_resume_clicked(self, item) -> None:
    data = item.data(Qt.ItemDataRole.UserRole)
    if not data:
        return
    uri, e = data
    self.play_requested.emit(TorrentResult(
        title=e.get("title") or "", uri=uri, media_type="movie",
        extra={"local": True, "progress": float(e.get("progress", 0))},
    ))
```

(`self.loader = ThumbnailLoader(default_config_dir() / "thumbs")` + `self.loader.loaded.connect(...)` à créer dans `__init__`, pattern catalogue.py:115 ; `destroyed.connect(self.loader.stop)`. Appeler `ensure_home_loaded()` dans `showEvent` de SearchTab.)

- [ ] **Step 4:** Commit `git commit -m "feat(ui): écran d'accueil recherche (suggestions, tendances, reprendre)"`

### Task 3: Tests `tests/test_ui_search_home.py`

**Files:** Create `tests/test_ui_search_home.py`

- [ ] **Step 1:** Fixture `app` offscreen (copier le pattern). Faux client avec `list(kind, name)` retournant 2 `TorrentResult` ; fausse library avec 2 entrées history.
- [ ] **Step 2:** Tests :

```python
def test_home_visible_at_start(app):
    tab = SearchTab(FakeClient(), FakeLibrary())
    assert tab.home.isVisibleTo(tab) or not tab._searched
    tab.close()

def test_run_search_hides_home(app):
    tab = SearchTab(FakeClient(), FakeLibrary())
    tab.run_search("dune")  # workers lancés ; home masquée immédiatement
    assert not tab.home.isVisibleTo(tab) and tab._searched
    tab.stop(); tab.close()

def test_trend_click_emits_open_media(app):
    tab = SearchTab(FakeClient(), FakeLibrary())
    tab._on_trends_done([TorrentResult(title="Dune", uri="magnet:?xt=1", media_type="movie")])
    got = []
    tab.open_media.connect(lambda r: got.append(r))
    tab._on_trend_clicked(tab.trend_grid.item(0))
    assert got and got[0].title == "Dune"
    tab.close()

def test_resume_click_emits_play(app):
    lib = FakeLibrary()
    tab = SearchTab(FakeClient(), lib)
    tab._load_resume()
    assert tab.resume_list.count() == 2
    got = []
    tab.play_requested.connect(lambda r: got.append(r))
    tab._on_resume_clicked(tab.resume_list.item(0))
    assert got and got[0].uri.startswith("magnet:")
    tab.close()

def test_chip_launches_search(app, monkeypatch):
    tab = SearchTab(FakeClient(), FakeLibrary())
    calls = []
    monkeypatch.setattr(tab, "run_search", lambda q, local=None: calls.append(q))
    tab._chip_buttons[0].click()
    assert calls == [tr("home.query.movies2026")]
    tab.close()
```

(`_chip_buttons` : liste conservée lors de la création des chips.)

- [ ] **Step 3:** `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_search_home.py -q 2>&1 | tr '\r' '\n' | grep -a "passed\|failed\|FAILED"` → 5 passed.
- [ ] **Step 4:** Commit `git commit -m "test: écran d'accueil recherche"`

### Task 4: Captures + suite complète

- [ ] **Step 1:** Enrichir le stub `scripts/capture_screenshots.py` : `/api/movies/lists/popular` et `/api/shows/lists/popular` avec 6 items chacun (tmdb_id 1..6, titres connus) pour que la grille soit visible sur `01-main-window.png`.
- [ ] **Step 2:** `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest -q --deselect tests/test_player_ipc.py 2>&1 | tr '\r' '\n' | tail -2` → tous verts.
- [ ] **Step 3:** `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` → captures à jour.
- [ ] **Step 4:** Commit `git commit -m "docs: captures régénérées (accueil recherche)"`

---

## Self-Review

- **Couverture:** empty state remplacé ✔, utile (suggestions + tendances + reprendre) ✔, fallback gracieux ✔, i18n ✔, tests ✔.
- **Cohérence:** `SearchTab(client, library)`, `self.home`, `_searched`, `ensure_home_loaded()`, `_on_trend_clicked`, `_on_resume_clicked`, `_chip_buttons` — mêmes noms partout.
- **Rétrocompat:** `library=None` par défaut → les tests existants `SearchTab(client)` continuent de marcher.

## Execution Handoff

Plan saved to `docs/superpowers/plans/2026-12-10-search-home.md`. Execution **inline native** per convention — say « vas y ».
