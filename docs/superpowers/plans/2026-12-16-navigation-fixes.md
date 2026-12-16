# Navigation Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Corriger les onze défauts de navigation confirmés dans Pitare sans régresser les parcours existants, avec une couverture TDD pour chaque correction.

**Architecture:** `MainWindow` reste propriétaire de la vue d’origine et des raccourcis globaux, tandis que `MediaDetailPage` possède une pile interne pouvant contenir plusieurs médias reliés par des pages acteurs. Les helpers de média courant ciblent le média le plus récent ; les données d’œuvre et le prédicat d’identité restent partagés afin que Recherche, Bibliothèque et Palette adoptent la même règle d’activation.

**Tech Stack:** Python 3.12, PySide6/Qt Widgets, pytest, QtTest offscreen, Git Bash sous Windows.

## Contraintes d’exécution et de vérification

- Travailler dans le worktree dédié à cette implémentation ; ne jamais modifier `vendor/elementum`.
- Suivre les tâches dans l’ordre : les tâches 3, 6 et 9 réutilisent les helpers introduits précédemment.
- Lancer chaque commande depuis la racine du repo. Les commandes ci-dessous placent pytest en arrière-plan, attendent uniquement ce PID, puis affichent le log. Ne jamais lancer un run full unique et ne jamais tuer globalement les processus Python.
- Les tests UI utilisent `QT_QPA_PLATFORM=offscreen` et `QT_QPA_FONTDIR=/c/Windows/Fonts`. Les logs sont dans `C:/Users/hz230/.vibe/tmp/*.log`.
- « Remplacer la méthode » signifie remplacer intégralement la méthode existante par la définition fournie, sans conserver une seconde définition plus bas dans le fichier.

### Task 1: Préserver la vue d’origine et débouncer Catalogue/Anime

**Files:**
- Modify: `pitare/ui/main_window.py:495-515`
- Modify: `pitare/ui/catalogue.py:115-145,854-860`
- Modify: `pitare/ui/anime_tab.py:145-170,968-974`
- Test: `tests/test_ui_shortcuts.py`
- Test: `tests/test_ui_catalogue.py`
- Test: `tests/test_ui_anime_tab.py`

- [ ] **Step 1: Write the failing tests**

Ajouter à `tests/test_ui_shortcuts.py` :

```python
def test_detail_return_row_survives_reentry_from_detail(app, window, monkeypatch):
    first = TorrentResult(title="Film A", uri="", media_type="movie", extra={"tmdb_id": 1})
    second = TorrentResult(title="Film B", uri="", media_type="movie", extra={"tmdb_id": 2})
    monkeypatch.setattr(window.detail_page, "show_media", lambda result: None)
    window.stack.setCurrentIndex(0)
    window._show_detail(first)
    assert window._detail_return_row == 0
    window._show_detail(second)
    assert window._detail_return_row == 0
    window._on_detail_back()
    assert window.stack.currentIndex() == 0
```

Ajouter à `tests/test_ui_catalogue.py` :

```python
def test_card_open_is_debounced(app, catalogue):
    opened = []
    catalogue.open_media.connect(opened.append)
    catalogue.grid.setCurrentRow(0)
    catalogue._on_open()
    catalogue._on_open()
    assert len(opened) == 1
```

Ajouter à `tests/test_ui_anime_tab.py` :

```python
def test_ui_anime_tab_open_media_is_debounced(app, browse_calls, tmp_path):
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w._on_loaded(_entries(3))
    opened = []
    w.open_media.connect(opened.append)
    w.grid.setCurrentRow(0)
    w._on_open()
    w._on_open()
    assert len(opened) == 1
    w.stop()
    w.loader.stop()
    w.deleteLater()
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_shortcuts.py::test_detail_return_row_survives_reentry_from_detail tests/test_ui_catalogue.py::test_card_open_is_debounced tests/test_ui_anime_tab.py::test_ui_anime_tab_open_media_is_debounced -v > C:/Users/hz230/.vibe/tmp/nav-task01-red.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task01-red.log; exit "$rc"
```

Attendu : ÉCHEC ; `_detail_return_row` vaut 6 après la seconde ouverture et chaque grille émet deux fois.

- [ ] **Step 3: Write the minimal implementation**

Dans `pitare/ui/main_window.py`, remplacer `_show_detail` :

```python
    def _show_detail(self, result) -> None:
        if self.stack.currentIndex() != 6:
            self._detail_return_row = self.stack.currentIndex()
        self.detail_page.show_media(result)
        self._switch_stack(6)
```

Dans `pitare/ui/catalogue.py`, ajouter `import time` après `from __future__ import annotations`, puis ajouter dans `__init__`, immédiatement après `self._thumb_items` :

```python
        self._last_open: dict[str, float] = {}
```

Remplacer `_on_open` et ajouter `_claim_open` juste au-dessus :

```python
    def _claim_open(self, key: str, delay: float = 0.5) -> bool:
        now = time.monotonic()
        if now - self._last_open.get(key, 0.0) < delay:
            return False
        self._last_open[key] = now
        return True

    def _on_open(self) -> None:
        if not self._claim_open("grid"):
            return
        item = self.grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(result, TorrentResult):
            self.open_media.emit(result)
```

Dans `pitare/ui/anime_tab.py`, ajouter `import time` après `import logging`, puis ajouter dans `__init__`, immédiatement après `self._thumb_items` :

```python
        self._last_open: dict[str, float] = {}
```

Remplacer `_on_open` et ajouter `_claim_open` juste au-dessus :

```python
    def _claim_open(self, key: str, delay: float = 0.5) -> bool:
        now = time.monotonic()
        if now - self._last_open.get(key, 0.0) < delay:
            return False
        self._last_open[key] = now
        return True

    def _on_open(self) -> None:
        if not self._claim_open("grid"):
            return
        item = self.grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if result is not None:
            self.open_media.emit(result)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_shortcuts.py::test_detail_return_row_survives_reentry_from_detail tests/test_ui_shortcuts.py::test_escape_goes_back_from_detail_page tests/test_ui_catalogue.py::test_card_open_is_debounced tests/test_ui_anime_tab.py::test_ui_anime_tab_open_media_is_debounced tests/test_ui_anime_tab.py::test_ui_anime_tab_open_media_signal tests/test_ui_tabs.py::test_main_window_builds_with_tabs -v > C:/Users/hz230/.vibe/tmp/nav-task01-green.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task01-green.log; exit "$rc"
```

Attendu : PASS, 6 tests.

- [ ] **Step 5: Commit**

```bash
git add pitare/ui/main_window.py pitare/ui/catalogue.py pitare/ui/anime_tab.py tests/test_ui_shortcuts.py tests/test_ui_catalogue.py tests/test_ui_anime_tab.py
git commit -m "fix: preserve detail origin and debounce card activation"
```

### Task 2: Restaurer le niveau courant lors d’un retour pendant le chargement

**Files:**
- Modify: `pitare/ui/media_detail_page.py:648-687`
- Test: `tests/test_ui_media_detail.py`

- [ ] **Step 1: Write the failing test**

Ajouter à `tests/test_ui_media_detail.py` :

```python
def test_back_during_episode_fetch_restores_seasons(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._stack = [
        ("media", _show_result()),
        ("seasons", {"seasons": [{"season_number": 1, "episode_count": 3}]}),
    ]
    page._intent = ("episodes", lambda: {"season_number": 1, "episodes": []})
    page._set_view("episodes")
    page._set_list_state("loading")
    exited = []
    page.back_requested.connect(lambda: exited.append(True))
    page.back()
    assert exited == []
    assert page.view == "seasons"
    assert page._intent is None
    assert page._list_state == "ready"
    page.close()
    page.deleteLater()
```

- [ ] **Step 2: Run test to verify it fails**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_media_detail.py::test_back_during_episode_fetch_restores_seasons -v > C:/Users/hz230/.vibe/tmp/nav-task02-red.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task02-red.log; exit "$rc"
```

Attendu : ÉCHEC ; le retour émet `back_requested` au lieu de restaurer `seasons`.

- [ ] **Step 3: Write the minimal implementation**

Remplacer `back` dans `pitare/ui/media_detail_page.py` :

```python
    def back(self) -> None:
        """Annule d'abord un fetch en vol sans dépiler un niveau pas encore empilé."""
        if self._intent is not None:
            self._stop_worker()
            self._intent = None
            self._set_list_state("ready")
            if len(self._stack) > 1:
                self._set_view(self._stack[-1][0])
            else:
                self.back_requested.emit()
            return
        if self._stack and self._stack[-1][0] == "person":
            self._stop_worker()
            self._stack.pop()
            self._intent = None
            self._set_list_state("ready")
            self._set_view(self._stack[-1][0] if self._stack else "empty")
            return
        if len(self._stack) <= 1 or (len(self._stack) == 2 and self._stack[0][0] == "media"):
            self._stop_worker()
            self.back_requested.emit()
            return
        self._stop_worker()
        self._stack.pop()
        self._intent = None
        self._set_list_state("ready")
        self._set_view(self._stack[-1][0])
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_media_detail.py::test_back_during_episode_fetch_restores_seasons tests/test_ui_media_detail.py::test_back_from_root_cancels_running_worker tests/test_ui_tabs.py::test_page_back_at_root_emits_back_requested tests/test_ui_tabs.py::test_page_back_button_depiles_internal_stack -v > C:/Users/hz230/.vibe/tmp/nav-task02-green.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task02-green.log; exit "$rc"
```

Attendu : PASS, 4 tests ; le retour racine et le retour série déjà chargée restent inchangés.

- [ ] **Step 5: Commit**

```bash
git add pitare/ui/media_detail_page.py tests/test_ui_media_detail.py
git commit -m "fix: restore current detail level when cancelling loads"
```

### Task 3: Conserver l’historique Film → Acteur → Film et restaurer le hero

**Files:**
- Modify: `pitare/ui/media_detail_page.py:397-475,478-500,534-576,604-687,724-748,900-920,1148-1205,1475-1490`
- Test: `tests/test_ui_media_detail.py:145-190`

- [ ] **Step 1: Write the failing test**

Ajouter à `tests/test_ui_media_detail.py` :

```python
def test_media_person_media_back_restores_person_then_original_movie(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=PersonClient())
    original = TorrentResult(
        title="Film A", uri="magnet:a", media_type="movie",
        extra={"tmdb_id": 1, "overview": "Synopsis du film A"},
    )
    page.show_media(original)
    _wait_workers(page)
    page.show_person(819)
    _wait_workers(page)
    assert page.title_label.text() == "Edward Norton"
    page.person_grid.setCurrentRow(0)
    page._on_person_card_clicked()
    _wait_workers(page)
    assert [name for name, _payload in page._stack] == [
        "media", "streams", "person", "media", "streams",
    ]
    assert page.current_title() == "Fight Club"
    page.back()
    assert page.view == "person"
    assert page.title_label.text() == "Edward Norton"
    page.back()
    assert page.view == "streams"
    assert page.title_label.text() == "Film A"
    assert page.overview_label.text() == "Synopsis du film A"
    page.close()
    page.deleteLater()
```

Adapter dans le même fichier `test_person_page_renders_header_and_credits` : remplacer son assertion finale sur `_stack[0]` par les deux assertions suivantes, afin qu’elle vérifie le nouveau média plutôt que la racine historique :

```python
    assert page._stack[-2][0] == "media"
    assert page._stack[-2][1].title == "Fight Club"
    assert page.current_title() == "Fight Club"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_media_detail.py::test_media_person_media_back_restores_person_then_original_movie -v > C:/Users/hz230/.vibe/tmp/nav-task03-red.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task03-red.log; exit "$rc"
```

Attendu : ÉCHEC ; le clic filmographie réinitialise actuellement la pile et le retour part au catalogue.

- [ ] **Step 3: Write the minimal implementation**

Dans `pitare/ui/media_detail_page.py`, remplacer `show_media` et ajouter `_set_media_hero` juste après :

```python
    def show_media(self, result: TorrentResult, preserve_history: bool = False) -> None:
        """Ouvre un média ; depuis une filmographie, conserve le chemin qui y mène."""
        self._stop_worker()
        if preserve_history and self._stack:
            self._stack.append(("media", result))
        else:
            self._stack = [("media", result)]
        self._intent = None
        self.current_episode = None
        self.streams = []
        self._excluded_sources = set()
        self.streams_table.setRowCount(0)
        self._list_state = "ready"
        self._set_view("media")
        self._set_media_hero(result)
        self._update_library_buttons(result)
        self._update_watched_button()
        self._update_daemon_library_button()
        tmdb_id = int(result.extra.get("tmdb_id") or 0)
        if result.media_type in SHOW_TYPES:
            if isinstance(result.extra, dict) and result.extra.get("anime") and tmdb_id == 0:
                self._show_anime_seasons(int(result.extra.get("episodes_count") or 0))
            else:
                self._start_fetch("seasons", lambda: self._fetch_show_details(tmdb_id))
        else:
            self._start_fetch(
                "streams",
                lambda progress_cb=None, streams_cb=None, providers_cb=None: self.client.streams_progressive(
                    tmdb_id, "movie", title=result.title, progress_cb=progress_cb,
                    streams_cb=streams_cb, providers_cb=providers_cb,
                ),
                streaming=True,
            )
            if tmdb_id:
                self._start_detail_fetch(lambda: self.client.movie(tmdb_id))

    def _set_media_hero(self, result: TorrentResult) -> None:
        extra = dict(result.extra) if isinstance(result.extra, dict) else {}
        extra.setdefault("media_type", result.media_type)
        self.title_label.setText(result.title)
        self._populate_header(extra)
        tmdb_id = int(extra.get("tmdb_id") or 0)
        poster = extra.get("poster") or extra.get("image")
        backdrop = extra.get("backdrop")
        if tmdb_id:
            self._poster_key = f"poster:{tmdb_id}"
            self._banner_key = f"banner:{tmdb_id}"
        else:
            self._poster_key = f"poster:0:{result.title}"
            self._banner_key = f"banner:0:{result.title}"
        self.hero.set_backdrop(None)
        self.hero.set_poster(placeholder_for(result.title, self.poster_label.size(), theme=self._theme))
        self.loader.request(self._poster_key, poster, result.title)
        self.loader.request(self._banner_key, backdrop, result.title, initials=False)
```

Remplacer `_on_person_card_clicked` :

```python
    def _on_person_card_clicked(self) -> None:
        item = self.person_grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(result, TorrentResult):
            self.show_media(result, preserve_history=True)
```

Remplacer `_anime_fallback_media`, `_episode_search_params`, `_season_context`, `_is_anime`, `current_title`, `_media_result` et `_tmdb_id` par les définitions suivantes, et ajouter `_current_media_index` :

```python
    def _current_media_index(self) -> int:
        for index in range(len(self._stack) - 1, -1, -1):
            name, payload = self._stack[index]
            if name == "media" and isinstance(payload, TorrentResult):
                return index
        return -1

    def _media_result(self):
        index = self._current_media_index()
        return self._stack[index][1] if index >= 0 else None

    def _tmdb_id(self) -> int:
        media = self._media_result()
        if isinstance(media, TorrentResult) and isinstance(media.extra, dict):
            return int(media.extra.get("tmdb_id") or 0)
        return 0

    def current_title(self) -> str:
        media = self._media_result()
        return media.title if isinstance(media, TorrentResult) else ""

    def _anime_fallback_media(self):
        media = self._media_result()
        if not isinstance(media, TorrentResult) or self._tmdb_id():
            return None
        extra = media.extra if isinstance(media.extra, dict) else {}
        return media if extra.get("anime") else None

    def _episode_search_params(self, season: int, episode: int) -> tuple[list[str], int | None]:
        from ..episode_queries import absolute_episode_number, alt_titles_for

        root = self._media_result()
        show_detail = None
        seasons = None
        media_index = self._current_media_index()
        for name, payload in self._stack[max(0, media_index):]:
            if name == "seasons" and isinstance(payload, dict):
                show_detail = payload
                seasons = payload.get("seasons") or []
        primary = root.title if isinstance(root, TorrentResult) else ""
        alt = alt_titles_for(primary, root.extra if isinstance(root, TorrentResult) else None, show_detail)
        absolute = absolute_episode_number(seasons, season, episode) if seasons else episode
        return alt, absolute

    def _season_context(self, season: int) -> tuple[int | None, int | None]:
        seasons = None
        media_index = self._current_media_index()
        for name, payload in self._stack[max(0, media_index):]:
            if name == "seasons" and isinstance(payload, dict):
                seasons = payload.get("seasons") or []
        last = None
        count = None
        for item in seasons or []:
            try:
                season_number = int(item.get("season_number") or 0)
                episode_count = int(item.get("episode_count") or 0)
            except (TypeError, ValueError):
                continue
            if season_number > 0:
                last = season_number if last is None else max(last, season_number)
            if season_number == season:
                count = episode_count
        return last, count

    def _is_anime(self) -> bool:
        if self._anime_fallback_media() is not None:
            return True
        media = self._media_result()
        if not isinstance(media, TorrentResult):
            return False
        for genre in (media.extra or {}).get("genres") or []:
            if isinstance(genre, dict) and int(genre.get("id") or 0) == 16:
                return True
            if isinstance(genre, str) and genre.strip().lower() == "animation":
                return True
        return False
```

Dans `_on_media_detail_done`, remplacer l’instruction qui cherche le premier média par :

```python
        media = self._media_result()
```

Dans `_render` (branches `seasons` et `episodes`) et dans `_on_list_context_menu`, remplacer chacune des trois instructions `media = next((p for n, p in self._stack if n == "media"), None)` par :

```python
            media = self._media_result()
```

Pour `_on_list_context_menu`, conserver l’indentation de huit espaces au lieu de douze.

Remplacer `back` et ajouter `_restore_current_hero` :

```python
    def _restore_current_hero(self) -> None:
        if self._stack and self._stack[-1][0] == "person":
            return
        media = self._media_result()
        if isinstance(media, TorrentResult):
            self._set_media_hero(media)
            self._update_library_buttons(media)
            self._update_watched_button()
            self._update_daemon_library_button()

    def back(self) -> None:
        media_index = self._current_media_index()
        if self._intent is not None:
            self._stop_worker()
            self._intent = None
            self._set_list_state("ready")
            if len(self._stack) == media_index + 1 and media_index >= 0:
                if media_index > 0:
                    del self._stack[media_index:]
                    self._restore_current_hero()
                    self._set_view(self._stack[-1][0])
                else:
                    self.back_requested.emit()
            elif self._stack:
                self._restore_current_hero()
                self._set_view(self._stack[-1][0])
            else:
                self.back_requested.emit()
            return
        if self._stack and self._stack[-1][0] == "person":
            self._stop_worker()
            self._stack.pop()
            self._set_list_state("ready")
            self._restore_current_hero()
            self._set_view(self._stack[-1][0] if self._stack else "empty")
            return
        if media_index < 0:
            self._stop_worker()
            self.back_requested.emit()
            return
        if len(self._stack) <= media_index + 2:
            self._stop_worker()
            if media_index > 0:
                del self._stack[media_index:]
                self._set_list_state("ready")
                self._restore_current_hero()
                self._set_view(self._stack[-1][0])
            else:
                self.back_requested.emit()
            return
        self._stop_worker()
        self._stack.pop()
        self._set_list_state("ready")
        self._restore_current_hero()
        self._set_view(self._stack[-1][0])
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_media_detail.py::test_media_person_media_back_restores_person_then_original_movie tests/test_ui_media_detail.py::test_person_page_renders_header_and_credits tests/test_ui_media_detail.py::test_back_from_person_returns_to_media tests/test_ui_media_detail.py::test_back_during_episode_fetch_restores_seasons tests/test_ui_media_detail.py::test_series_episode_search_uses_original_and_english_alt_titles tests/test_ui_media_detail.py::test_detail_fetch_of_previous_media_does_not_pollute_new_header tests/test_ui_tabs.py::test_page_navigates_show_seasons_episodes_streams tests/test_ui_tabs.py::test_page_back_button_depiles_internal_stack -v > C:/Users/hz230/.vibe/tmp/nav-task03-green.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task03-green.log; exit "$rc"
```

Attendu : PASS, 8 tests.

- [ ] **Step 5: Commit**

```bash
git add pitare/ui/media_detail_page.py tests/test_ui_media_detail.py
git commit -m "fix: preserve actor navigation and restore media hero"
```

### Task 4: Restaurer les métadonnées d’œuvre dans Historique

**Files:**
- Modify: `pitare/ui/library_view.py:190-216`
- Test: `tests/test_ui_library_view.py`
- Test: `tests/test_ui_shortcuts.py`

- [ ] **Step 1: Write the failing tests**

Ajouter à `tests/test_ui_library_view.py` :

```python
def test_history_entry_keeps_show_identity_and_episode_metadata(app, tmp_path):
    lib = _lib(tmp_path)
    lib.record_play(
        "magnet:episode", "GoT S01E02", 0.4,
        extra={
            "work_key": "tmdb:tv:42", "kind": "tv", "tmdb_id": 42,
            "anilist_id": 0, "poster": "poster.jpg", "overview": "Résumé",
            "season": 1, "episode": 2,
        },
    )
    view = LibraryView(lib)
    entry = view._entries()["history"][0]
    assert entry["kind"] == "tv"
    assert entry["tmdb_id"] == 42
    assert entry["poster"] == "poster.jpg"
    assert entry["last_season"] == 1
    assert entry["last_episode"] == 2
    view.close()
```

Ajouter à `tests/test_ui_shortcuts.py` :

```python
def test_open_history_work_detail_uses_show_branch(app, window, monkeypatch):
    opened = []
    monkeypatch.setattr(window, "_show_detail", opened.append)
    window._open_work_detail({
        "work_key": "tmdb:tv:42", "title": "GoT", "kind": "tv",
        "tmdb_id": 42, "anilist_id": 0, "poster": "poster.jpg",
    })
    assert len(opened) == 1
    assert opened[0].media_type == "tv"
    assert opened[0].extra["tmdb_id"] == 42
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_library_view.py::test_history_entry_keeps_show_identity_and_episode_metadata tests/test_ui_shortcuts.py::test_open_history_work_detail_uses_show_branch -v > C:/Users/hz230/.vibe/tmp/nav-task04-red.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task04-red.log; exit "$rc"
```

Attendu : ÉCHEC sur le test `LibraryView` ; `kind`, `poster` et les informations d’épisode sont perdus.

- [ ] **Step 3: Write the minimal implementation**

Dans `pitare/ui/library_view.py`, ajouter `_history_entry` et remplacer `_entries` :

```python
    @staticmethod
    def _history_entry(entry: dict, work: dict, work_key: str) -> dict:
        def as_int(value) -> int:
            try:
                return int(value or 0)
            except (TypeError, ValueError):
                return 0

        parts = work_key.split(":")
        tmdb_id = as_int(entry.get("tmdb_id") or work.get("tmdb_id"))
        anilist_id = as_int(entry.get("anilist_id") or work.get("anilist_id"))
        if len(parts) == 3 and parts[0] == "tmdb":
            tmdb_id = tmdb_id or as_int(parts[2])
        elif len(parts) == 2 and parts[0] == "anilist":
            anilist_id = anilist_id or as_int(parts[1])
        kind = entry.get("kind") or work.get("kind")
        if not kind or kind == "history":
            if anilist_id and not tmdb_id:
                kind = "anime"
            elif len(parts) == 3 and parts[0] == "tmdb":
                kind = parts[1]
            else:
                kind = "movie"
        return {
            **work,
            "work_key": work_key,
            "title": entry.get("title") or work.get("title") or work.get("last_title") or "",
            "uri": entry.get("uri", ""),
            "progress": entry.get("progress", 0),
            "last_played": entry.get("last_played") or entry.get("updated") or 0,
            "kind": kind,
            "poster": entry.get("poster") or work.get("poster") or "",
            "overview": entry.get("overview") or work.get("overview") or "",
            "tmdb_id": tmdb_id,
            "anilist_id": anilist_id,
            "last_season": entry.get("season", work.get("last_season")),
            "last_episode": entry.get("episode", work.get("last_episode")),
        }

    def _entries(self) -> dict[str, list[dict]]:
        works = self.library.works()
        ongoing = [w for w in works if w.get("last_uri") and 0.02 <= float(w.get("last_progress") or 0) < 0.98]
        favorites = [w for w in works if w.get("favorite")]
        tracking = [w for w in works if w.get("tracking")]
        watched = [w for w in works if self.library.work_watched(w.get("work_key") or "", self._seasons.get(w.get("work_key") or ""))]
        torrents = [w for w in works if (w.get("work_key") or "").startswith("local:")]
        by_work: dict[str, dict] = {}
        for entry in self.library.history():
            work_key = entry.get("work_key") or f"local:{entry.get('uri', '')}"
            current = by_work.get(work_key)
            if current is not None and (entry.get("last_played") or 0) <= (current.get("last_played") or 0):
                continue
            work = self.library.data["works"].get(work_key, {})
            by_work[work_key] = self._history_entry(entry, work, work_key)
        history = sorted(by_work.values(), key=lambda item: item.get("last_played") or 0, reverse=True)
        return {
            "ongoing": ongoing, "favorites": favorites, "tracking": tracking,
            "watched": watched, "torrents": torrents, "history": history,
        }
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_library_view.py::test_history_entry_keeps_show_identity_and_episode_metadata tests/test_ui_library_view.py::test_history_grouped_by_work tests/test_ui_shortcuts.py::test_open_history_work_detail_uses_show_branch tests/test_ui_shortcuts.py::test_play_entry_keeps_work_metadata tests/test_ui_shortcuts.py::test_poll_done_records_work_metadata -v > C:/Users/hz230/.vibe/tmp/nav-task04-green.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task04-green.log; exit "$rc"
```

Attendu : PASS, 5 tests.

- [ ] **Step 5: Commit**

```bash
git add pitare/ui/library_view.py tests/test_ui_library_view.py tests/test_ui_shortcuts.py
git commit -m "fix: retain work identity in history cards"
```

### Task 5: Réparer les raccourcis de section et la réactivation de la section courante

**Files:**
- Modify: `pitare/ui/main_window.py:321-327`
- Modify: `pitare/ui/sidebar.py:85-95,209-214`
- Test: `tests/test_ui_shortcuts.py`
- Test: `tests/test_ui_sidebar.py`

- [ ] **Step 1: Write the failing tests**

Ajouter à `tests/test_ui_shortcuts.py` :

```python
def test_ctrl_section_shortcuts_leave_detail(app, window):
    for key, expected_row in (
        (Qt.Key.Key_L, 0),
        (Qt.Key.Key_D, 3),
        (Qt.Key.Key_H, 4),
    ):
        window.stack.setCurrentIndex(6)
        QApplication.setActiveWindow(window)
        QTest.keyClick(window, key, Qt.ControlModifier)
        QTest.qWait(30)
        assert window.stack.currentIndex() == expected_row


def test_active_section_request_leaves_detail(app, window):
    window.sidebar.set_current(0)
    window.stack.setCurrentIndex(6)
    window.sidebar.list.itemPressed.emit(window.sidebar.list.item(0))
    assert window.stack.currentIndex() == 0
    window.stack.setCurrentIndex(6)
    window.sidebar.set_current(0)
    assert window.stack.currentIndex() == 0
```

Ajouter à `tests/test_ui_sidebar.py` :

```python
def test_set_current_same_row_emits_section_changed(app):
    sb = _sidebar()
    rows = []
    sb.section_changed.connect(rows.append)
    sb.set_current(0)
    assert rows == [0]
    sb.list.setCurrentRow(1)
    rows.clear()
    sb.list.itemPressed.emit(sb.list.item(1))
    assert rows == [1]
    sb.close()
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_shortcuts.py::test_ctrl_section_shortcuts_leave_detail tests/test_ui_shortcuts.py::test_active_section_request_leaves_detail tests/test_ui_sidebar.py::test_set_current_same_row_emits_section_changed -v > C:/Users/hz230/.vibe/tmp/nav-task05-red.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task05-red.log; exit "$rc"
```

Attendu : ÉCHEC ; les raccourcis visent `setCurrentRow`, la fiche reste affichée et la ligne active n’émet rien.

- [ ] **Step 3: Write the minimal implementation**

Dans `pitare/ui/main_window.py`, remplacer les trois raccourcis par :

```python
        QShortcut(QKeySequence("Ctrl+L"), self, activated=lambda: self.sidebar.set_current(0))
        QShortcut(QKeySequence("Ctrl+D"), self, activated=lambda: self.sidebar.set_current(3))
        QShortcut(QKeySequence("Ctrl+H"), self, activated=lambda: self.sidebar.set_current(4))
```

Dans `pitare/ui/sidebar.py`, ajouter la connexion suivante immédiatement après les deux connexions `currentRowChanged` :

```python
        self.list.itemPressed.connect(self._on_item_pressed)
```

Remplacer `set_current` et ajouter `_on_item_pressed` :

```python
    def _on_item_pressed(self, item: QListWidgetItem) -> None:
        row = self.list.row(item)
        if row == self.list.currentRow():
            self.section_changed.emit(row)

    def set_current(self, row: int) -> None:
        if self.list.currentRow() == row:
            self.section_changed.emit(row)
        else:
            self.list.setCurrentRow(row)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_shortcuts.py::test_ctrl_section_shortcuts_leave_detail tests/test_ui_shortcuts.py::test_active_section_request_leaves_detail tests/test_ui_sidebar.py tests/test_ui_command_palette.py::test_palette_goto_action tests/test_ui_command_palette.py::test_palette_actions_when_empty_query -v > C:/Users/hz230/.vibe/tmp/nav-task05-green.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task05-green.log; exit "$rc"
```

Attendu : PASS ; les différents chemins de navigation n’émettent qu’une transition par action.

- [ ] **Step 5: Commit**

```bash
git add pitare/ui/main_window.py pitare/ui/sidebar.py tests/test_ui_shortcuts.py tests/test_ui_sidebar.py
git commit -m "fix: make section shortcuts and reselection leave detail"
```

### Task 6: Réinitialiser tous les filtres de streams à chaque nouvelle fiche

**Files:**
- Modify: `pitare/ui/media_detail_page.py:275-330,397-405,1270-1337`
- Test: `tests/test_ui_media_detail.py`

- [ ] **Step 1: Write the failing test**

Ajouter à `tests/test_ui_media_detail.py` :

```python
def test_show_media_resets_all_stream_filters(app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt as _Qt

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._view = "streams"
    page.streams = _streams_fixture()
    page._render_streams_table()
    page._set_quality_filter("1080p")
    page.seeds_chip.setChecked(True)
    page.filter_input.setText("ranma")
    page.exclude_input.setText("autre")
    page.size_combo.setCurrentIndex(page.size_combo.findText(">2 Go"))
    model = page.providers_combo.model()
    for index in range(model.rowCount()):
        model.item(index).setCheckState(_Qt.CheckState.Unchecked)
    page.show_media(TorrentResult(
        title="Film B", uri="", media_type="movie", extra={"tmdb_id": 2},
    ))
    _wait_workers(page)
    assert page._quality_filter == ""
    assert page._quality_chips[""].isChecked()
    assert not page.seeds_chip.isChecked()
    assert page.filter_input.text() == ""
    assert page.exclude_input.text() == ""
    assert page.size_combo.currentData() == ""
    assert page._checked_providers() is None
    page.close()
    page.deleteLater()
```

- [ ] **Step 2: Run test to verify it fails**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_media_detail.py::test_show_media_resets_all_stream_filters -v > C:/Users/hz230/.vibe/tmp/nav-task06-red.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task06-red.log; exit "$rc"
```

Attendu : ÉCHEC ; au moins un filtre conserve sa valeur après `show_media`.

- [ ] **Step 3: Write the minimal implementation**

Dans `pitare/ui/media_detail_page.py`, ajouter `_reset_stream_filters` avant `_set_quality_filter` :

```python
    def _reset_stream_filters(self) -> None:
        widgets = (
            self.seeds_chip, self.filter_input, self.exclude_input,
            self.size_combo, self.providers_combo,
        )
        for widget in widgets:
            widget.blockSignals(True)
        for button in self._quality_chips.values():
            button.blockSignals(True)
        self._quality_filter = ""
        for key, button in self._quality_chips.items():
            button.setChecked(key == "")
        self.seeds_chip.setChecked(False)
        self.filter_input.clear()
        self.exclude_input.clear()
        self.size_combo.setCurrentIndex(0)
        self._provider_sources_key = None
        self._providers_model.clear()
        for button in self._quality_chips.values():
            button.blockSignals(False)
        for widget in widgets:
            widget.blockSignals(False)
        self._update_providers_combo_text()
```

Dans `show_media`, remplacer le bloc de réinitialisation des streams par :

```python
        self.current_episode = None
        self.streams = []
        self._reset_stream_filters()
        self._excluded_sources = set()
        self.streams_table.setRowCount(0)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_media_detail.py::test_show_media_resets_all_stream_filters tests/test_ui_media_detail.py::test_filter_bar_combines_text_size_providers tests/test_ui_media_detail.py::test_quality_chips_are_chipsoft_and_exclusive tests/test_ui_detail_library.py::test_streams_quality_chips_filter -v > C:/Users/hz230/.vibe/tmp/nav-task06-green.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task06-green.log; exit "$rc"
```

Attendu : PASS, 4 tests ; les filtres restent combinables à l’intérieur d’une même fiche.

- [ ] **Step 5: Commit**

```bash
git add pitare/ui/media_detail_page.py tests/test_ui_media_detail.py
git commit -m "fix: reset stream filters between media details"
```

### Task 7: Conserver la sélection des téléchargements entre deux polls

**Files:**
- Modify: `pitare/ui/downloads_view.py:95-180`
- Test: `tests/test_ui_downloads_view.py`

- [ ] **Step 1: Write the failing test**

Ajouter à `tests/test_ui_downloads_view.py` :

```python
def test_poll_preserves_selected_torrent_by_info_hash(app):
    client = ElementumClient(session=FakeSession([("/api/torrents", {"torrents": []})]))
    view = DownloadsView(client)
    first = {
        "name": "A", "info_hash": "a" * 40, "progress": 0.4,
        "download_rate": 1024, "upload_rate": 0, "size_bytes": 1000,
        "state": "downloading",
    }
    second = {
        "name": "B", "info_hash": "b" * 40, "progress": 0.2,
        "download_rate": 1024, "upload_rate": 0, "size_bytes": 1000,
        "state": "downloading",
    }
    view._on_status_done({"torrents": [first, second]})
    view.table.setCurrentCell(1, 0)
    view._on_status_done({"torrents": [dict(second, progress=0.3), dict(first, progress=0.5)]})
    assert view.table.currentRow() == 0
    assert view.table.item(view.table.currentRow(), 0).data(256) == "b" * 40
    assert view.delete_btn.isEnabled()
    view.deleteLater()
```

- [ ] **Step 2: Run test to verify it fails**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_downloads_view.py::test_poll_preserves_selected_torrent_by_info_hash -v > C:/Users/hz230/.vibe/tmp/nav-task07-red.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task07-red.log; exit "$rc"
```

Attendu : ÉCHEC ; `currentRow()` devient -1 après le second statut.

- [ ] **Step 3: Write the minimal implementation**

Remplacer `_on_status_done` dans `pitare/ui/downloads_view.py` :

```python
    def _on_status_done(self, status: dict) -> None:
        selected_hash = None
        current_row = self.table.currentRow()
        current_name = self.table.item(current_row, 0) if current_row >= 0 else None
        if current_name is not None:
            selected_hash = current_name.data(Qt.ItemDataRole.UserRole) or current_name.text()
        torrents = status.get("torrents", [])
        if isinstance(torrents, dict):
            torrents = list(torrents.values())
        self.table.setRowCount(0)
        for row, torrent in enumerate(torrents):
            self.table.insertRow(row)
            progress = float(torrent.get("progress", 0) or 0)
            rate = int(torrent.get("download_rate", 0) or 0)
            size = int(torrent.get("size_bytes", 0) or 0)
            remaining = max(0, size * (1 - progress))
            eta = format_eta(remaining / rate) if rate > 0 and remaining > 0 else "-"
            cells = [
                str(torrent.get("name", torrent.get("info_hash", ""))),
                None,
                tr("downloads.rate").format(v=f"{rate / 1024:.0f}"),
                tr("downloads.rate").format(v=f"{int(torrent.get('upload_rate', 0) or 0) / 1024:.0f}"),
                eta,
                self._state_label(str(torrent.get("state", ""))),
            ]
            for col, value in enumerate(cells):
                if col == 1:
                    cell = QWidget()
                    cell.setObjectName("dlProgressCell")
                    cell_layout = QHBoxLayout(cell)
                    cell_layout.setContentsMargins(8, 0, 8, 0)
                    cell_layout.setSpacing(8)
                    bar = QProgressBar()
                    bar.setObjectName("dlProgress")
                    bar.setRange(0, 100)
                    percent = round(progress * 100)
                    bar.setValue(percent)
                    bar.setTextVisible(False)
                    bar.setFixedHeight(8)
                    cell_layout.addWidget(bar, 1)
                    percent_label = QLabel(f"{percent}%")
                    percent_label.setObjectName("dlPercent")
                    percent_label.setMinimumWidth(34)
                    percent_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    cell_layout.addWidget(percent_label)
                    self.table.setCellWidget(row, col, cell)
                    continue
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, torrent.get("info_hash", ""))
                if col in (2, 3):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, col, item)
        if selected_hash is not None:
            for row in range(self.table.rowCount()):
                name_item = self.table.item(row, 0)
                info_hash = name_item.data(Qt.ItemDataRole.UserRole) or name_item.text()
                if info_hash == selected_hash:
                    self.table.setCurrentCell(row, 0)
                    break
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setVisible(bool(torrents))
        self.empty_wrap.setVisible(not torrents)
        self.status_label.setText(tr_plural("downloads.count", len(torrents)))
        self._fit_progress_column()
        self._update_actions()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_downloads_view.py -v > C:/Users/hz230/.vibe/tmp/nav-task07-green.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task07-green.log; exit "$rc"
```

Attendu : PASS pour tout `test_ui_downloads_view.py`, y compris sélection, progression et états traduits.

- [ ] **Step 5: Commit**

```bash
git add pitare/ui/downloads_view.py tests/test_ui_downloads_view.py
git commit -m "fix: preserve download selection across polls"
```

### Task 8: Ajouter la navigation clavier des cartes, le focus visible et Alt+Left

**Files:**
- Modify: `pitare/ui/card_grid.py:130-155,175-200,225-245,385-405`
- Modify: `pitare/ui/theme.py:368-380`
- Modify: `pitare/ui/main_window.py:321-330,390-420`
- Test: `tests/test_ui_card_grid.py`
- Test: `tests/test_design_tokens.py`
- Test: `tests/test_ui_shortcuts.py`

- [ ] **Step 1: Write the failing tests**

Ajouter à `tests/test_ui_card_grid.py` :

```python
def test_arrow_keys_move_card_focus_by_visual_row(app):
    host, grid = _make_grid(12, grid_mode=True)
    host.resize(1000, 900)
    host.show()
    QTest.qWait(100)
    first_row_y = grid._cards[0].geometry().y()
    columns = sum(card.geometry().y() == first_row_y for card in grid._cards)
    assert columns >= 2
    grid.setCurrentRow(0)
    QTest.keyClick(grid._cards[0], Qt.Key.Key_Right)
    assert grid.currentItem() is grid.item(1)
    QTest.keyClick(grid._cards[1], Qt.Key.Key_Down)
    assert grid.currentItem() is grid.item(1 + columns)
    QTest.keyClick(grid._cards[1 + columns], Qt.Key.Key_Left)
    assert grid.currentItem() is grid.item(columns)
    QTest.keyClick(grid._cards[columns], Qt.Key.Key_Up)
    assert grid.currentItem() is grid.item(0)
    assert grid._cards[0].hasFocus()
    host.close()
```

Ajouter à `tests/test_design_tokens.py` :

```python
def test_card_grid_keyboard_focus_is_visible():
    qss = stylesheet("dark")
    selector = "CardGrid#cardGrid QLabel#cardGridCard:focus"
    assert selector in qss
    block = qss.split(selector, 1)[1].split("}", 1)[0]
    assert "border: 2px solid" in block
```

Ajouter à `tests/test_ui_shortcuts.py` :

```python
def test_alt_left_uses_detail_internal_back(app, window):
    called = []
    window.detail_page.back = lambda: called.append(True)
    window.stack.setCurrentIndex(6)
    QApplication.setActiveWindow(window)
    QTest.keyClick(window, Qt.Key.Key_Left, Qt.AltModifier)
    QTest.qWait(30)
    assert called == [True]
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_card_grid.py::test_arrow_keys_move_card_focus_by_visual_row tests/test_design_tokens.py::test_card_grid_keyboard_focus_is_visible tests/test_ui_shortcuts.py::test_alt_left_uses_detail_internal_back -v > C:/Users/hz230/.vibe/tmp/nav-task08-red.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task08-red.log; exit "$rc"
```

Attendu : ÉCHEC ; les flèches ne changent pas de carte, le sélecteur `:focus` est absent et Alt+Left n’appelle pas `back`.

- [ ] **Step 3: Write the minimal implementation**

Dans `pitare/ui/card_grid.py`, remplacer `Card.keyPressEvent` :

```python
    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._grid._activate(self._proxy, activated=True)
            return
        if self._grid.move_focus(self._proxy, event.key()):
            return
        super().keyPressEvent(event)
```

Ajouter `self._columns = 1` dans `CardGrid.__init__`, immédiatement après `self._grid_mode = False`, puis ajouter `move_focus` après `setCurrentRow` :

```python
    def move_focus(self, item, key: int) -> bool:
        if item not in self._items or not self._cards:
            return False
        columns = max(1, self._columns)
        deltas = {
            Qt.Key.Key_Left: -1,
            Qt.Key.Key_Right: 1,
            Qt.Key.Key_Up: -columns,
            Qt.Key.Key_Down: columns,
        }
        delta = deltas.get(key)
        if delta is None:
            return False
        current = self._items.index(item)
        target = max(0, min(len(self._items) - 1, current + delta))
        self.setCurrentRow(target)
        self.ensureWidgetVisible(self._cards[target], 20, 20)
        return True
```

Dans `_reflow`, ajouter cette instruction juste après le calcul de `cols` et avant la boucle de placement :

```python
        self._columns = cols
```

Dans `pitare/ui/theme.py`, ajouter après la règle `QLabel#cardGridCard:hover` :

```python
CardGrid#cardGrid QLabel#cardGridCard:focus {{ border: 2px solid {t['accent']}; background: {t['accent_soft']}; }}
```

Dans `pitare/ui/main_window.py`, ajouter après le raccourci Échap :

```python
        QShortcut(QKeySequence("Alt+Left"), self, activated=self._on_alt_left)
```

Ajouter `_on_alt_left` juste avant `_on_escape` :

```python
    def _on_alt_left(self) -> None:
        if QApplication.activeModalWidget() is not None:
            return
        if self.stack.currentIndex() == 6:
            self.detail_page.back()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_card_grid.py tests/test_design_tokens.py::test_card_grid_keyboard_focus_is_visible tests/test_design_tokens.py::test_qss_defines_all_states tests/test_design_tokens.py::test_focus_states_visible_in_qss tests/test_ui_shortcuts.py::test_alt_left_uses_detail_internal_back tests/test_ui_shortcuts.py::test_escape_goes_back_from_detail_page -v > C:/Users/hz230/.vibe/tmp/nav-task08-green.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task08-green.log; exit "$rc"
```

Attendu : PASS ; les anciens tests de géométrie, de clic et de focus QSS restent verts.

- [ ] **Step 5: Commit**

```bash
git add pitare/ui/card_grid.py pitare/ui/theme.py pitare/ui/main_window.py tests/test_ui_card_grid.py tests/test_design_tokens.py tests/test_ui_shortcuts.py
git commit -m "feat: add keyboard navigation to cards and detail"
```

### Task 9: Relancer Réessayer avec le média et l’épisode réellement affichés

**Files:**
- Modify: `pitare/ui/media_detail_page.py:1560-1575`
- Test: `tests/test_ui_media_detail.py:920-940`

- [ ] **Step 1: Write the failing test**

Ajouter à `tests/test_ui_media_detail.py` :

```python
def test_streams_retry_uses_current_episode_not_stale_detail_media(app, tmp_path, monkeypatch):
    class RetryClient(StubClient):
        def __init__(self):
            super().__init__()
            self.multi_calls = []

        def show(self, tmdb_id, lang=None):
            return {"seasons": [{"season_number": 1, "episode_count": 3}]}

        def season(self, tmdb_id, number):
            return {"season_number": number, "episodes": [
                {"episode_number": 1, "name": "Pilot", "overview": "", "air_date": ""},
            ]}

        def streams_progressive_multi(self, title, season, episode, **kwargs):
            self.multi_calls.append((title, season, episode))
            return []

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    client = RetryClient()
    page = MediaDetailPage(client=client)
    page.show_media(_show_result())
    _wait_workers(page)
    page.open_season(1)
    _wait_workers(page)
    page.open_episode(1, 1)
    _wait_workers(page)
    page._detail_media = TorrentResult(
        title="Ancien film", uri="", media_type="movie", extra={"tmdb_id": 999},
    )
    page._on_streams_retry()
    _wait_workers(page)
    assert client.multi_calls == [("Game of Thrones", 1, 1), ("Game of Thrones", 1, 1)]
    assert page.current_title() == "Game of Thrones"
    assert page.current_episode == (1, 1)
    page.close()
    page.deleteLater()
```

Dans `test_streams_empty_state_with_retry`, remplacer le bloc qui renseigne `_detail_media` et espionne `show_media` par :

```python
    current = TorrentResult(title="Film A", uri="magnet:a", media_type="movie", extra={"tmdb_id": 1})
    page._stack = [("media", current)]
    called = []
    page.show_media = lambda media, preserve_history=False: called.append((media, preserve_history))
    page.streams_retry_btn.click()
    assert called == [(current, False)]
```

- [ ] **Step 2: Run test to verify it fails**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_media_detail.py::test_streams_retry_uses_current_episode_not_stale_detail_media -v > C:/Users/hz230/.vibe/tmp/nav-task09-red.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task09-red.log; exit "$rc"
```

Attendu : ÉCHEC ; le handler rouvre « Ancien film » au lieu de relancer l’épisode courant.

- [ ] **Step 3: Write the minimal implementation**

Remplacer `_on_streams_retry` :

```python
    def _on_streams_retry(self) -> None:
        """Réessaie l'épisode ou le film courant, jamais le dernier fetch de détail."""
        if self.current_episode is not None:
            season, episode = self.current_episode
            if self._stack and self._stack[-1][0] == "streams":
                self._stack.pop()
            self.open_episode(season, episode)
            return
        media = self._media_result()
        if isinstance(media, TorrentResult):
            self.show_media(media, preserve_history=self._current_media_index() > 0)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_media_detail.py::test_streams_retry_uses_current_episode_not_stale_detail_media tests/test_ui_media_detail.py::test_streams_empty_state_with_retry tests/test_ui_media_detail.py::test_series_episode_search_uses_original_and_english_alt_titles tests/test_ui_media_detail.py::test_media_person_media_back_restores_person_then_original_movie -v > C:/Users/hz230/.vibe/tmp/nav-task09-green.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task09-green.log; exit "$rc"
```

Attendu : PASS, 4 tests.

- [ ] **Step 5: Commit**

```bash
git add pitare/ui/media_detail_page.py tests/test_ui_media_detail.py
git commit -m "fix: retry streams for the displayed media"
```

### Task 10: Uniformiser le clic sur les œuvres sans changer les torrents bruts

**Files:**
- Modify: `pitare/library.py:45-75`
- Modify: `pitare/ui/search_tab.py:1507-1518`
- Modify: `pitare/ui/library_view.py:389-400`
- Modify: `pitare/ui/command_palette.py:365-385`
- Test: `tests/test_library.py`
- Test: `tests/test_ui_search_local.py`
- Test: `tests/test_ui_library_view.py:145-175`
- Test: `tests/test_ui_command_palette.py`

- [ ] **Step 1: Write the failing tests**

Ajouter à `tests/test_library.py` :

```python
def test_has_media_identity_for_results_and_works():
    from pitare.daemon.client import TorrentResult
    from pitare.library import has_media_identity

    identified = TorrentResult(
        title="Série", uri="magnet:identified", media_type="tv",
        extra={"local": True, "tmdb_id": 42, "work_key": "tmdb:tv:42"},
    )
    raw = TorrentResult(
        title="Brut", uri="magnet:raw", media_type="torrent",
        extra={"local": True, "work_key": "local:magnet:raw"},
    )
    assert has_media_identity(identified)
    assert has_media_identity({"work_key": "anilist:21", "anilist_id": 21})
    assert not has_media_identity(raw)
```

Ajouter à `tests/test_ui_search_local.py` :

```python
def test_identified_local_card_opens_media(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    result = TorrentResult(
        title="Série locale", uri="magnet:show", media_type="tv",
        extra={"local": True, "tmdb_id": 42, "work_key": "tmdb:tv:42"},
    )
    tab._local_results = [result]
    tab._render()
    opened, played = [], []
    tab.open_media.connect(opened.append)
    tab.play_requested.connect(played.append)
    tab.local_grid.setCurrentRow(0)
    tab._on_open_local()
    assert opened == [result]
    assert played == []
    tab.close()
    tab.deleteLater()
```

Ajouter à `tests/test_ui_library_view.py` :

```python
def test_identified_history_card_opens_detail(app, tmp_path):
    lib = _lib(tmp_path)
    lib.record_play(
        "magnet:show", "GoT S01E01", 0.4,
        extra={"work_key": "tmdb:tv:42", "kind": "tv", "tmdb_id": 42},
    )
    view = LibraryView(lib)
    opened, played = [], []
    view.open_media.connect(opened.append)
    view.play_requested.connect(played.append)
    grid = view.sections["history"]
    grid.setCurrentRow(0)
    view._on_card_clicked(grid)
    assert len(opened) == 1 and opened[0]["tmdb_id"] == 42
    assert played == []
    view.close()
```

Ajouter à `tests/test_ui_command_palette.py` :

```python
def test_palette_identified_local_result_is_media(app, window, monkeypatch):
    result = TorrentResult(
        title="Série locale", uri="magnet:show", media_type="tv",
        extra={"local": True, "tmdb_id": 42, "work_key": "tmdb:tv:42"},
    )
    monkeypatch.setattr(window, "_local_results_for", lambda query: [result])
    pal = CommandPalette(window)
    added_media = []
    monkeypatch.setattr(pal, "_add_media", lambda media, sub_extra="": added_media.append(media))
    monkeypatch.setattr(pal, "_spawn", lambda *args: None)
    monkeypatch.setattr(pal, "_spawn_raw", lambda *args: None)
    pal.edit.setText("série")
    pal._run_search()
    assert added_media == [result]
    pal.close()
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_library.py::test_has_media_identity_for_results_and_works tests/test_ui_search_local.py::test_identified_local_card_opens_media tests/test_ui_library_view.py::test_identified_history_card_opens_detail tests/test_ui_command_palette.py::test_palette_identified_local_result_is_media -v > C:/Users/hz230/.vibe/tmp/nav-task10-red.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task10-red.log; exit "$rc"
```

Attendu : ÉCHEC ; le prédicat n’existe pas et les trois points d’entrée choisissent la lecture directe.

- [ ] **Step 3: Write the minimal implementation and adapt the existing raw-torrent test**

Dans `pitare/library.py`, ajouter après `work_key_of` :

```python
def has_media_identity(value) -> bool:
    """Vrai pour une œuvre TMDB/AniList, faux pour un torrent strictement local."""
    if isinstance(value, dict):
        extra = value
    else:
        extra = value.extra if isinstance(getattr(value, "extra", None), dict) else {}
    try:
        tmdb_id = int(extra.get("tmdb_id") or 0)
        anilist_id = int(extra.get("anilist_id") or 0)
    except (TypeError, ValueError):
        tmdb_id = 0
        anilist_id = 0
    work_key = str(extra.get("work_key") or "")
    return bool(tmdb_id or anilist_id or (work_key and not work_key.startswith("local:")))
```

Dans `pitare/ui/search_tab.py`, ajouter `from ..library import has_media_identity` aux imports, puis remplacer `_on_open_local` :

```python
    def _on_open_local(self) -> None:
        if not self._claim_open("local"):
            return
        item = self.local_grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(result, TorrentResult):
            return
        if has_media_identity(result):
            self.open_media.emit(result)
        elif result.uri:
            self.play_requested.emit(result)
```

Dans `pitare/ui/library_view.py`, importer `has_media_identity` depuis `..library` et remplacer `_on_card_clicked` :

```python
    def _on_card_clicked(self, grid: QListWidget) -> None:
        """Une œuvre ouvre sa fiche ; seul un torrent brut local reprend directement."""
        key = id(grid)
        if not self._claim_open(f"grid{key}"):
            return
        work = self._current_work(grid)
        if not work:
            return
        if has_media_identity(work):
            self.open_media.emit(work)
        elif work.get("last_uri") or work.get("uri"):
            self.play_requested.emit(self._work_torrent(work))
        else:
            self.open_media.emit(work)
```

Dans `pitare/ui/command_palette.py`, ajouter `from ..library import has_media_identity` aux imports et remplacer uniquement la boucle des résultats locaux dans `_run_search` :

```python
        for result in self.main._local_results_for(query):
            if has_media_identity(result):
                self._add_media(result, tr("search.local.chip"))
            elif result.uri:
                self._add_torrent(result)
```

Dans `tests/test_ui_library_view.py`, conserver `test_ongoing_card_click_emits_play` comme garde du comportement torrent brut en remplaçant intégralement son appel à `lib.record_play` par :

```python
    lib.record_play("magnet:a", "Torrent brut", 0.5)
```

Le reste de ce test reste identique : il doit continuer à recevoir une lecture directe. Aucun changement n’est requis dans `test_local_results_prepended_and_play_direct` ni `test_grids_single_click_open_media`, dont les cartes locales sont des torrents sans identité.

- [ ] **Step 4: Run tests to verify they pass**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_library.py::test_has_media_identity_for_results_and_works tests/test_ui_search_local.py::test_identified_local_card_opens_media tests/test_ui_search_local.py::test_local_results_prepended_and_play_direct tests/test_ui_search_local.py::test_grids_single_click_open_media tests/test_ui_library_view.py::test_identified_history_card_opens_detail tests/test_ui_library_view.py::test_ongoing_card_click_emits_play tests/test_ui_library_view.py::test_favorite_card_without_uri_opens_detail tests/test_ui_command_palette.py::test_palette_identified_local_result_is_media tests/test_ui_command_palette.py::test_palette_enter_media_opens_detail -v > C:/Users/hz230/.vibe/tmp/nav-task10-green.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-task10-green.log; exit "$rc"
```

Attendu : PASS, 9 tests ; les œuvres ouvrent leur fiche et les torrents bruts conservent leur lecture directe.

- [ ] **Step 5: Commit**

```bash
git add pitare/library.py pitare/ui/search_tab.py pitare/ui/library_view.py pitare/ui/command_palette.py tests/test_library.py tests/test_ui_search_local.py tests/test_ui_library_view.py tests/test_ui_command_palette.py
git commit -m "fix: make work card activation consistent across views"
```

## Vérification finale transverse

Exécuter les six lots séparément, dans l’ordre, et attendre la fin de chacun avant de lancer le suivant. Chaque commande est indépendante et reste sous le seuil du watchdog.

- [ ] **Lot 1 — modèle, daemon et design**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_anime.py tests/test_app.py tests/test_burst.py tests/test_config.py tests/test_daemon_client.py tests/test_design_tokens.py tests/test_episode_dialog.py tests/test_episode_queries.py tests/test_i18n.py -v > C:/Users/hz230/.vibe/tmp/nav-final-1.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-final-1.log; exit "$rc"
```

Attendu : PASS.

- [ ] **Lot 2 — bibliothèque, player et providers**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_library.py tests/test_logo.py tests/test_player.py tests/test_player_ipc.py tests/test_player_vlc.py tests/test_provider_policy.py tests/test_providers_custom.py tests/test_resources.py tests/test_search_queries.py -v > C:/Users/hz230/.vibe/tmp/nav-final-2.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-final-2.log; exit "$rc"
```

Attendu : PASS.

- [ ] **Lot 3 — streams et premiers écrans UI**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_streams_grid.py tests/test_subtitles.py tests/test_ui_anime_detail.py tests/test_ui_anime_tab.py tests/test_ui_card_grid.py tests/test_ui_catalogue.py tests/test_ui_command_palette.py tests/test_ui_daemon_menu.py tests/test_ui_detail_library.py -v > C:/Users/hz230/.vibe/tmp/nav-final-3.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-final-3.log; exit "$rc"
```

Attendu : PASS.

- [ ] **Lot 4 — dialogues, téléchargements et composants**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_dialogs.py tests/test_ui_downloads_view.py tests/test_ui_filter_chips.py tests/test_ui_filter_layout.py tests/test_ui_genre_picker.py tests/test_ui_hero_banner.py tests/test_ui_icons.py tests/test_ui_library_view.py tests/test_ui_media_detail.py -v > C:/Users/hz230/.vibe/tmp/nav-final-4.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-final-4.log; exit "$rc"
```

Attendu : PASS.

- [ ] **Lot 5 — navigation et recherche**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_mini_player.py tests/test_ui_motion.py tests/test_ui_queue_panel.py tests/test_ui_search_home.py tests/test_ui_search_local.py tests/test_ui_search_raw_grid.py tests/test_ui_search_sections.py tests/test_ui_settings_view.py tests/test_ui_shortcuts.py -v > C:/Users/hz230/.vibe/tmp/nav-final-5.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-final-5.log; exit "$rc"
```

Attendu : PASS.

- [ ] **Lot 6 — fin de suite UI et workers**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_ui_sidebar.py tests/test_ui_splash.py tests/test_ui_subtitle_dialog.py tests/test_ui_tabs.py tests/test_ui_thumbnails.py tests/test_ui_titlebar.py tests/test_ui_toasts.py tests/test_workers.py -v > C:/Users/hz230/.vibe/tmp/nav-final-6.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-final-6.log; exit "$rc"
```

Attendu : PASS.

- [ ] **Régénérer et revoir les captures UI**

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py > C:/Users/hz230/.vibe/tmp/nav-screenshots.log 2>&1 & pid=$!; wait "$pid"; rc=$?; cat C:/Users/hz230/.vibe/tmp/nav-screenshots.log; exit "$rc"
```

Attendu : code retour 0. Revoir au minimum les captures contenant une grille de cartes et une fiche détail : pas de régression de mise en page, focus non capturé artificiellement, hero du bon média. Ajouter les captures réellement modifiées au commit final.

- [ ] **Vérifier le périmètre et commiter les captures**

```bash
git status --short
git diff --check
git add docs/screenshots
git commit -m "test: refresh navigation UI screenshots"
```

Attendu : `git diff --check` ne produit rien. Si aucune capture n’a changé, omettre les deux dernières commandes plutôt que créer un commit vide.
