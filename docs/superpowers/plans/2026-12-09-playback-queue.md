# File d'attente de lecture + épisode suivant automatique — Plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Exécution en natif (pas de sous-agents).

**Goal:** rendre la file d'attente (`MainWindow.queue`, déjà présente mais jamais alimentée) utilisable depuis l'UI, et lancer automatiquement l'épisode suivant quand une lecture d'épisode se termine.

**Architecture:** un signal `enqueue_requested` émis par les tables de streams (clic droit) alimente `MainWindow._enqueue` (existant) ; le mini-lecteur gagne un bouton "File (n)" ouvrant un QMenu de gestion ; la détection de fin de lecture dans `_poll_status` (pos/dur ≥ 0,98) déclenche un worker qui récupère les streams de l'épisode suivant via `MediaDetailPage.next_episode()`.

**Tech Stack:** PySide6 (Qt), Python 3.12, client HTTP local `ElementumClient` (127.0.0.1 uniquement).

**Contraintes projet (AGENTS.md) :** tests Qt en `test_ui_*` avec `QT_QPA_PLATFORM=offscreen` uniquement dans le fixture ; suite verte avant chaque push (`py -3.12 -m pytest -q --deselect tests/test_player_ipc.py`) ; captures `docs/screenshots/` régénérées après modif UI ; fichiers CRLF édités avec l'outil edit ; un commit par tâche ; i18n FR+EN pour toute nouvelle chaîne (`tests/test_i18n.py`).

---

### Task 1: Clic droit "Ajouter à la file" sur les tables de streams

**Files:**
- Modify: `pitare/ui/media_detail_page.py`
- Modify: `pitare/ui/search_tab.py`
- Modify: `pitare/ui/main_window.py`
- Test: `tests/test_ui_tabs.py`

- [ ] **Step 1: Test** — dans `tests/test_ui_tabs.py`, ajouter :

```python
def test_streams_table_context_menu_enqueues(app):
    client = ElementumClient(session=FakeSession([matrix_streams_route()]))
    page = MediaDetailPage(client)
    page.show_media(TorrentResult(title="The Matrix", uri="", media_type="movie", extra={"tmdb_id": 603}))
    assert wait_view(page, "streams")
    enqueued = []
    page.enqueue_requested.connect(enqueued.append)
    page._on_streams_context_menu(0)  # simule le clic droit sur la ligne 0
    assert len(enqueued) == 1 and enqueued[0].title.startswith("The.Matrix")
```

- [ ] **Step 2: Run** — `py -3.12 -m pytest tests/test_ui_tabs.py::test_streams_table_context_menu_enqueues -q` → FAIL (`enqueue_requested` n'existe pas).

- [ ] **Step 3: Implémentation** — `media_detail_page.py` :
  - Ajouter le signal `enqueue_requested = Signal(object)` sur `MediaDetailPage`.
  - Dans `__init__`, sur `self.streams_table` : `setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)` + `customContextMenuRequested.connect(self._on_streams_context_menu)`.
  - Méthode :

```python
    def _on_streams_context_menu(self, pos) -> None:
        item = self.streams_table.itemAt(pos)
        if item is None:
            return
        stream = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(stream, TorrentResult):
            return
        menu = QMenu(self)
        act_play = menu.addAction(tr("ctx.play_now"))
        act_queue = menu.addAction(tr("ctx.add_to_queue"))
        chosen = menu.exec(self.streams_table.viewport().mapToGlobal(pos))
        if chosen is act_play:
            self.play_requested.emit(stream)
        elif chosen is act_queue:
            self.enqueue_requested.emit(stream)
```

  - `search_tab.py` : idem sur `self.table` (mode raw) avec `play_requested` (existant) et nouveau `enqueue_requested = Signal(object)`.
  - `main_window.py` : connecter `self.search_tab.enqueue_requested.connect(self._enqueue)` et `self.detail_page.enqueue_requested.connect(self._enqueue)` ; dans `_enqueue`, ajouter `self.notify(tr("toast.queued").format(title=result.title), "info")` et `self.mini.set_queue_count(len(self.queue))`.
  - i18n FR/EN : `ctx.play_now` = "Lire maintenant" / "Play now", `ctx.add_to_queue` = "Ajouter à la file" / "Add to queue", `toast.queued` = "Ajouté à la file : {title}" / "Added to queue: {title}".

- [ ] **Step 4: Run tests** — `py -3.12 -m pytest tests/test_ui_tabs.py -q` → PASS.

- [ ] **Step 5: Commit** — `git add -A && git commit -m "feat(ui): clic droit 'Ajouter à la file' sur les tables de streams"` + push.

---

### Task 2: Bouton "File (n)" dans le mini-lecteur + menu de gestion

**Files:**
- Modify: `pitare/ui/mini_player.py`
- Modify: `pitare/ui/main_window.py`
- Test: `tests/test_ui_mini_player.py`, `tests/test_ui_shortcuts.py` (fixture window)

- [ ] **Step 1: Test** — `tests/test_ui_mini_player.py` :

```python
def test_queue_button_emits_and_count(app):
    mini = MiniPlayer()
    received = []
    mini.queue_clicked.connect(lambda: received.append(True))
    mini.set_queue_count(3)
    assert "3" in mini.queue_btn.text()
    mini.queue_btn.click()
    assert received == [True]
```

- [ ] **Step 2: Run** → FAIL.

- [ ] **Step 3: Implémentation** — `mini_player.py` : ajouter `queue_clicked = Signal()`, bouton `self.queue_btn = QPushButton("☰ 0")`, méthode `set_queue_count(n)` posant le texte `f"☰ {n}"` ; placer le bouton avant le stop. `main_window.py` : `self.mini.queue_clicked.connect(self._show_queue_menu)` ; méthode :

```python
    def _show_queue_menu(self) -> None:
        menu = QMenu(self)
        if not self.queue:
            menu.addAction(tr("queue.empty")).setEnabled(False)
        for i, item in enumerate(self.queue):
            act = menu.addAction(f"▶ {item.title}")
            act.triggered.connect(lambda _=False, i=i: self._play(self.queue.pop(i)) or self._refresh_queue_menu_count())
        if self.queue:
            menu.addSeparator()
            clear = menu.addAction(tr("queue.clear"))
            clear.triggered.connect(self._clear_queue)
        menu.exec(self.mini.queue_btn.mapToGlobal(self.mini.queue_btn.rect().bottomLeft()))

    def _clear_queue(self) -> None:
        self.queue.clear()
        self.mini.set_queue_count(0)

    def _refresh_queue_menu_count(self) -> None:
        self.mini.set_queue_count(len(self.queue))
```

  i18n : `queue.empty` = "File vide" / "Queue is empty", `queue.clear` = "Vider la file" / "Clear queue".

- [ ] **Step 4: Run** — `py -3.12 -m pytest tests/test_ui_mini_player.py tests/test_ui_shortcuts.py -q` → PASS.

- [ ] **Step 5: Commit + push.**

---

### Task 3: Épisode suivant automatique

**Files:**
- Modify: `pitare/ui/media_detail_page.py`
- Modify: `pitare/ui/main_window.py`
- Modify: `pitare/config.py`, `pitare/ui/settings_dialog.py`
- Test: `tests/test_ui_tabs.py`, `tests/test_ui_shortcuts.py`

- [ ] **Step 1: Test** — `tests/test_ui_tabs.py` : avec une fiche série (route seasons/episodes existante), `page.open_episode(1, 2)` puis `assert page.next_episode() == (1, 3)` ; après le dernier épisode, `assert page.next_episode() is None`.

- [ ] **Step 2: Run** → FAIL.

- [ ] **Step 3: Implémentation** :
  - `media_detail_page.py` : stocker `self.current_episode: tuple[int, int] | None = None` dans `open_episode` ; méthode :

```python
    def next_episode(self) -> tuple[int, int] | None:
        """(season, episode) suivant dans la saison en cours, ou None."""
        if self.current_episode is None:
            return None
        season, ep = self.current_episode
        for name, payload in self._stack:
            if name == "episodes" and isinstance(payload, dict):
                numbers = [int(e.get("episode_number") or 0) for e in payload.get("episodes") or []]
                if ep in numbers and numbers.index(ep) + 1 < len(numbers):
                    return season, numbers[numbers.index(ep) + 1]
        return None
```

  - `config.py` : `auto_next_episode: bool = True` ; `settings_dialog.py` : case à cocher "Lire l'épisode suivant automatiquement".
  - `main_window.py` : dans `_poll_status`, après calcul de pos/dur :

```python
        if (self.settings.auto_next_episode and dur > 0 and pos / dur >= 0.98
                and self.current is not None and not self._auto_next_fired):
            self._auto_next_fired = True
            self._try_auto_next_episode()
```

    avec `self._auto_next_fired = False` remis à False dans `_on_play_done` ; méthode + worker :

```python
    def _try_auto_next_episode(self) -> None:
        nxt = self.detail_page.next_episode()
        if nxt is None:
            return
        season, episode = nxt
        tmdb_id = self.detail_page._tmdb_id()
        title = self.detail_page.current_title()
        worker = _PlayWorker(lambda progress_cb=lambda s: None: (
            (lambda streams: streams[0] if streams else None)(
                self.client.streams(tmdb_id, "episode", season, episode, title=title)
            ), None))
        worker.done.connect(lambda result, _sub: self._play(result) if result else None)
        worker.failed.connect(lambda msg: self.notify(tr("toast.play_failed").format(message=msg), "error"))
        worker.start()
```

    (ajouter `current_title()` sur MediaDetailPage retournant le titre de la fiche courante).

- [ ] **Step 4: Run** — `py -3.12 -m pytest tests/test_ui_tabs.py tests/test_ui_shortcuts.py -q` → PASS.

- [ ] **Step 5: Commit + push.**

---

### Task 4: Vérification globale

- [ ] Suite complète `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py` → verte.
- [ ] `py -3.12 scripts/capture_screenshots.py` → captures régénérées, commit `docs/screenshots/`.
- [ ] Rebuild exe PyInstaller + zip.
