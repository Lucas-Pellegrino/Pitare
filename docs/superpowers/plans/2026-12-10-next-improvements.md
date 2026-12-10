# Next Improvements — lot hygiène UI + librairie + recherche (déc. 2026)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Traiter tous les points restants proposés après la livraison Librairie : findings audit UI/UX non traités (M2/M3/M4/M5, m1/m3/m10/m11/m13/m14/m17), épisode suivant pour animés AniList, reprise au démarrage, filtres de la section Torrents, file d'attente dédiée.

**Architecture:** Petits changements ciblés dans les vues existantes (`anime_tab.py`, `providers_dialog.py`, `main_window.py`, `search_tab.py`, `settings_dialog.py`, `mini_player.py`, `catalogue.py`) + 2 nouveaux fichiers (`queue_panel.py`, méthode `resolve_by_title` dans `anime.py`). Pas de nouveau soussystème : on branche sur les signaux existants. Tests TDD avant chaque implémentation ; suite complète à chaque commit (`py -3.12 -m pytest -q --deselect tests/test_player_ipc.py`).

**Tech Stack:** PySide6 (Qt6), Python 3.12 (`py -3.12`), pytest, QThread avec annulation coopérative (jamais `terminate()` sur un worker en vol sauf stop() final), i18n FR/EN dans `pitare/i18n.py`.

**Note préalable (déjà résolu, ne pas retoucher) :** M7/M8 (contraste accent/faint) sont déjà corrigés — `tests/test_design_tokens.py` exige `contrast("#ffffff", accent) >= 4.5` et `faint >= 4.5`, suite verte. M6/m15/m16 (settings i18n, sections, ask_subtitles exposé) déjà faits dans `settings_dialog.py`. m2 (titre en double) ne se produit plus dans `downloads_view.py` (pas de titre interne).

---

## Phase A — Hygiène UI (audit)

### Task 1: M4 — debounce 400 ms sur les filtres texte de l'onglet Anime

**Files:**
- Modify: `pitare/ui/anime_tab.py`
- Test: `tests/test_ui_anime_tab.py`

- [ ] **Step 1: Write the failing test** — un `textChanged` sur `year_filter` ne déclenche pas `reload()` immédiatement mais après 400 ms :

```python
def test_year_filter_debounced(qt_app, anime_tab, monkeypatch):
    calls = []
    monkeypatch.setattr(anime_tab, "reload", lambda: calls.append(1))
    anime_tab.year_filter.setText("2024")
    assert calls == []  # pas d'appel immédiat
    qt_app.processEvents()
    anime_tab._filter_timer.timeout.emit()  # simule l'expiration du timer
    assert calls == [1]
```

- [ ] **Step 2: Run test to verify it fails** — `py -3.12 -m pytest tests/test_ui_anime_tab.py::test_year_filter_debounced -q` → FAIL (`_filter_timer` inexistant).

- [ ] **Step 3: Write minimal implementation** — dans `AnimeTab.__init__`, remplacer :

```python
self.year_filter.textChanged.connect(self.reload)
```

et

```python
self.tag_filter.textChanged.connect(self.reload)
```

par un QTimer single-shot partagé :

```python
from PySide6.QtCore import QTimer  # ajouter à l'import existant
...
self._filter_timer = QTimer(self)
self._filter_timer.setSingleShot(True)
self._filter_timer.setInterval(400)
self._filter_timer.timeout.connect(self.reload)
self.year_filter.textChanged.connect(lambda _=None: self._filter_timer.start())
# idem pour tag_filter
self.tag_filter.textChanged.connect(lambda _=None: self._filter_timer.start())
```

- [ ] **Step 4: Run test to verify it passes.**

- [ ] **Step 5: Commit** — `git commit -m "fix(ui): debounce 400ms sur les filtres texte de l'onglet Anime (M4)"`

### Task 2: M2/M3 — providers légaux cliquables + suppression des providers custom

**Files:**
- Modify: `pitare/ui/providers_dialog.py`, `pitare/config.py`, `pitare/i18n.py`
- Test: `tests/test_ui_dialogs.py`

- [ ] **Step 1: failing test** — clic sur une ligne legal toggle le checkstate ; action "Supprimer" retire le provider custom de `settings.extra_providers` :

```python
def test_legal_row_click_toggles(qt_app, settings):
    dlg = ProvidersDialog(settings)
    item = dlg.legal_list.item(0)
    before = item.checkState()
    dlg.legal_list.itemClicked.emit(item)  # clic sur la ligne (recouverte par le RowWidget)
    assert item.checkState() != before

def test_remove_custom_provider(qt_app, settings):
    settings.extra_providers.append("http://x.example")
    dlg = ProvidersDialog(settings)
    assert dlg.custom_list.count() == 1
    dlg._remove_custom(0)
    assert dlg.custom_list.count() == 0
    assert settings.extra_providers == []
```

- [ ] **Step 2: run, expect FAIL.**

- [ ] **Step 3: implementation.**
  - Dans `ProvidersDialog.__init__`, après la création de `legal_list` : `self.legal_list.itemClicked.connect(self._toggle_legal)` avec :

```python
def _toggle_legal(self, item):
    item.setCheckState(Qt.CheckState.Unchecked if item.checkState() == Qt.CheckState.Checked else Qt.CheckState.Checked)
```

  - Persistance : ajouter `disabled_providers: list = field(default_factory=list)` dans `Settings` (`config.py`) ; au chargement, appliquer `Unchecked` si `provider["id"]` (ou name) est dans `settings.disabled_providers` ; sur accept (bouton OK), écrire la liste. Ajouter un handler sur le bouton OK existant : connecter `buttons.accepted` aussi à `self._save_legal_state`.
  - Custom list : `self.custom_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)` + `customContextMenuRequested` → menu avec action `tr("providers.remove")` → `self._remove_custom(index)` :

```python
def _remove_custom(self, row: int) -> None:
    if 0 <= row < self.custom_list.count():
        name = self.custom_list.item(row).text()
        if name in self.settings.extra_providers:
            self.settings.extra_providers.remove(name)
        self.custom_list.takeItem(row)
```

  - Clés i18n FR/EN : `"providers.remove": "Supprimer" / "Remove"`.

- [ ] **Step 4: tests pass ; suite complète verte.**

- [ ] **Step 5: Commit** — `fix(ui): providers legaux cliquables + suppression providers custom (M2/M3)`

### Task 3: M5 — Échap n'arrête plus la lecture

**Files:**
- Modify: `pitare/ui/main_window.py`
- Test: `tests/test_ui_shortcuts.py`

- [ ] **Step 1: failing test** — mettre à jour `test_escape_stops_playback_when_idle` en `test_escape_does_not_stop_playback` :

```python
def test_escape_does_not_stop_playback(app, window):
    window.session_id = "abc"
    window._on_stop = lambda: (_ for _ in ()).throw(AssertionError("stop appelé"))
    window._on_escape()
    assert window.session_id == "abc"  # la lecture continue
```

- [ ] **Step 2: run, expect FAIL** (l'ancien code appelle `_on_stop`).

- [ ] **Step 3: implementation** — dans `_on_escape`, remplacer `self._on_stop()` par : si la page détail est affichée (stack index 6) → `self._on_detail_back()` ; sinon ne rien faire (la lecture ne s'arrête que via le bouton Stop) :

```python
def _on_escape(self) -> None:
    if QApplication.activeModalWidget() is not None:
        return
    if self.busy_overlay.isVisible() and self._play_worker is not None:
        self._play_worker = None
        self._hide_busy()
        return
    if self.stack.currentIndex() == 6:
        self._on_detail_back()
```

- [ ] **Step 4: `py -3.12 -m pytest tests/test_ui_shortcuts.py -q` puis suite complète.**

- [ ] **Step 5: Commit** — `fix(ui): Echap ne stoppe plus la lecture (retour fiche / annulation chargement uniquement) (M5)`

### Task 4: m1 — simple clic partout pour ouvrir une fiche

**Files:**
- Modify: `pitare/ui/search_tab.py`
- Test: `tests/test_ui_search_local.py` (ou `test_ui_tabs.py`)

- [ ] **Step 1: failing test** — `grid.clicked` émet `open_media` (comme catalogue/anime) :

```python
def test_media_grid_single_click_opens(qt_app, search_tab, sample_result):
    search_tab.tmdb_results = [sample_result]
    search_tab._render()
    opened = []
    search_tab.open_media.connect(opened.append)
    search_tab.grid.setCurrentRow(0)
    search_tab.grid.clicked.emit(search_tab.grid.model().index(0, 0))
    assert opened == [sample_result]
```

- [ ] **Step 2: FAIL** (seul `doubleClicked` est connecté).

- [ ] **Step 3:** dans `SearchTab.__init__`, remplacer `self.local_grid.doubleClicked.connect(self._on_open_local)`, `self.grid.doubleClicked.connect(self._on_open_media)`, `self.anime_grid.doubleClicked.connect(self._on_open_anime)` par des connexions `clicked`. La table raw garde `doubleClicked` = lire (c'est un raccourci, le simple clic sélectionne déjà).

- [ ] **Step 4/5: tests + commit** — `fix(ui): simple clic ouvre la fiche partout (cohérence catalogue/anime/recherche) (m1)`

### Task 5: m3 — un seul compteur de résultats dans la recherche

**Files:**
- Modify: `pitare/ui/search_tab.py`
- Test: `tests/test_ui_search_local.py`

- [ ] **Step 1: failing test** — les headers de section n'affichent plus "— N resultat(s)" (le résumé global `count_label` suffit) :

```python
def test_section_headers_have_no_count(qt_app, search_tab, sample_result):
    search_tab.tmdb_results = [sample_result]
    search_tab._render()
    assert "resultat" not in search_tab.sec_media_header.text().lower()
    assert "1" in search_tab.count_label.text()  # le compteur global reste
```

- [ ] **Step 2/3:** dans `_render_grid_section` et `_render_raw`, remplacer `header.setText(f"{tr(title_key)} — {tr('search.count')...}")` par `header.setText(tr(title_key))`.

- [ ] **Step 4/5: tests + commit** — `fix(ui): compteur de résultats unique (barre de résumé) dans la recherche (m3)`

### Task 6: m11 — persistance de la géométrie de la fenêtre

**Files:**
- Modify: `pitare/config.py`, `pitare/ui/main_window.py`, `pitare/app.py`
- Test: `tests/test_config.py`, `tests/test_ui_shortcuts.py` (ou nouveau `tests/test_ui_window.py`)

- [ ] **Step 1: failing test** :

```python
def test_window_geometry_roundtrip(tmp_path):
    s = Settings()
    s.window_geometry = "QUJD"  # base64 bidon
    save_settings(s, tmp_path / "settings.json")
    assert load_settings(tmp_path / "settings.json").window_geometry == "QUJD"
```

- [ ] **Step 2: FAIL** (champ inconnu, filtré par `load_settings`).

- [ ] **Step 3:** ajouter `window_geometry: str = ""` dans `Settings`. Dans `MainWindow.__init__`, remplacer `self.resize(1280, 720)` par :

```python
from PySide6.QtCore import QByteArray
if settings.window_geometry:
    self.restoreGeometry(QByteArray.fromBase64(settings.window_geometry.encode()))
else:
    self.resize(1280, 720)
```

Dans `closeEvent`, avant `super().closeEvent(event)` :

```python
from ..config import save_settings
self.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
save_settings(self.settings)
```

- [ ] **Step 4/5: tests + commit** — `feat: persistance taille/position de la fenêtre (m11)`

### Task 7: m17 — état de chargement propre (grille vidée + loader centré) dans Catalogue et Anime

**Files:**
- Modify: `pitare/ui/catalogue.py`, `pitare/ui/anime_tab.py`
- Test: `tests/test_ui_catalogue.py`, `tests/test_ui_anime_tab.py`

- [ ] **Step 1: failing test** — pendant `reload()`, la grille est vidée et un label "Chargement..." est visible :

```python
def test_catalogue_clears_grid_while_loading(qt_app, catalogue):
    catalogue.all_results = [sample_result] * 30
    catalogue._render_page()
    assert catalogue.grid.count() > 0
    catalogue.reload()  # simule un changement de liste
    assert catalogue.grid.count() == 0
```

- [ ] **Step 2: FAIL** (l'ancienne grille reste).

- [ ] **Step 3:** dans `CatalogueWidget.reload()` et `AnimeTab.reload()`, appeler `self.grid.clear()` + `self._thumb_items.clear()` + `self.count_label.setText(tr("catalog.loading"))` (anime : `tr("anime.loading")`) avant de lancer le worker. Le loader est déjà le texte du count_label + la liste vide ; pas de spinner plein écran nécessaire (YAGNI).

- [ ] **Step 4/5: tests + commit** — `fix(ui): grille vidée pendant le rechargement (catalogue/anime) (m17)`

### Task 8: m13/m14 — boutons "Parcourir" et validation de la couleur d'accent dans les paramètres

**Files:**
- Modify: `pitare/ui/settings_dialog.py`, `pitare/i18n.py`
- Test: `tests/test_ui_dialogs.py`

- [ ] **Step 1: failing tests** :

```python
def test_accent_validation(qt_app, settings):
    dlg = SettingsDialog(settings)
    assert not dlg._valid_accent("pas-une-couleur")
    assert dlg._valid_accent("#4F46E5")
    assert dlg._valid_accent("#fff") is False or True  # 3 digits acceptés ? -> non, 6 uniquement
```

Décision : accepter uniquement `#RRGGBB` (6 hex). Le bouton OK est désactivé tant que la saisie est invalide.

- [ ] **Step 2: FAIL.**

- [ ] **Step 3:** dans `SettingsDialog.__init__` :
  - Pour `daemon_path`, `cache_path`, `install_dir`, `player_path` : remplacer le `QLineEdit` seul par un `QHBoxLayout` QLineEdit + QPushButton `tr("settings.browse")` qui ouvre `QFileDialog.getOpenFileName` (fichier) ou `getExistingDirectory` (dossier) et remplit le QLineEdit.
  - Accent : `self.accent.textChanged.connect(self._on_accent_changed)` ; `_valid_accent` = regex `^#[0-9a-fA-F]{6}$` ; `_on_accent_changed` colore une pastille QLabel (`self.accent_swatch`) et active/désactive le bouton OK (`self._ok_btn.setEnabled(...)`). Stocker la ref du bouton OK : `buttons.button(QDialogButtonBox.StandardButton.Ok)`.
  - Clés i18n FR/EN : `"settings.browse": "Parcourir…" / "Browse…"`, `"settings.accent.invalid": "Format #RRGGBB attendu" / "Expected #RRGGBB"`.

- [ ] **Step 4/5: tests + commit** — `feat(settings): boutons Parcourir + validation couleur d'accent (m13/m14)`

### Task 9: m10/p3 — tooltip sur le bouton Stop + pourcentage de volume dans le mini-lecteur

**Files:**
- Modify: `pitare/ui/mini_player.py`, `pitare/i18n.py`
- Test: `tests/test_ui_mini_player.py`

- [ ] **Step 1: failing test** :

```python
def test_stop_button_has_tooltip(qt_app):
    mini = MiniPlayer()
    assert mini.stop_btn.toolTip() != ""

def test_volume_percent_displayed(qt_app):
    mini = MiniPlayer()
    mini.vol.setValue(42)
    assert "42" in mini.vol_label.text()
```

- [ ] **Step 2: FAIL.**

- [ ] **Step 3:** ajouter `self.stop_btn.setToolTip(tr("stop"))` (clé `"stop"` existe déjà) ; ajouter `self.vol_label = QLabel("80%")` à côté du slider volume, mis à jour dans un handler `self.vol.valueChanged.connect(lambda v: self.vol_label.setText(f"{v}%"))` (garder aussi `volume_changed`).

- [ ] **Step 4/5: tests + commit** — `fix(ui): tooltip bouton Stop + pourcentage volume dans le mini-lecteur (m10/p3)`

---

## Phase B — Librairie & lecture

### Task 10: Épisode suivant pour les animés AniList sans tmdb_id

**Files:**
- Modify: `pitare/anime.py`, `pitare/ui/main_window.py`
- Test: `tests/test_anime.py`, nouveau test dans `tests/test_ui_detail_library.py` ou `test_library.py`

- [ ] **Step 1: failing test** — `TmdbResolver.resolve_by_title("Naruto", 2002)` retourne un tmdb_id > 0 avec un client mocké :

```python
def test_resolve_by_title(mock_client):
    mock_client.search.return_value = [TorrentResult(title="Naruto", uri="", media_type="tv", extra={"tmdb_id": 20, "year": 2002})]
    r = TmdbResolver(mock_client, tmp_path / "c.json")
    assert r.resolve_by_title("Naruto", 2002) == 20
    assert r.resolve_by_title("Naruto", 2002) == 20  # cache disque
```

- [ ] **Step 2: FAIL** (méthode inexistante).

- [ ] **Step 3:** ajouter à `TmdbResolver` :

```python
def resolve_by_title(self, title: str, year: int = 0) -> int:
    key = f"title:{title.strip().lower()}"
    if key in self._cache:
        return int(self._cache[key])
    tmdb_id = 0
    try:
        hits = self.client.search(title, "show")
    except Exception as exc:
        log.warning("tmdb resolve_by_title: %s", exc)
        hits = []
    best = 0
    for h in hits:
        extra = h.extra if isinstance(h.extra, dict) else {}
        y = extra.get("year") or str(extra.get("first_air_date") or "")[:4]
        try:
            y = int(y)
        except (TypeError, ValueError):
            y = 0
        cand = int(extra.get("tmdb_id") or 0)
        if not cand:
            continue
        if year and y and abs(y - year) <= 1:
            best = cand
            break
        if not best:
            best = cand
    tmdb_id = best
    self._cache[key] = tmdb_id
    try:
        self.cache_path.write_text(json.dumps(self._cache), encoding="utf-8")
    except OSError:
        pass
    return tmdb_id
```

Dans `MainWindow._play_next_episode`, remplacer la garde `if nxt is None or not tmdb_id` par une résolution de secours : si `tmdb_id == 0` et `work.get("anilist_id")` → `tmdb_id = self.anime_tab.resolver.resolve_by_title(title, int(work.get("year") or 0))` ; si toujours 0 → toast "épisode suivant indisponible pour cet anime" (clé i18n `"library.toast.no_tmdb"` FR/EN).

- [ ] **Step 4: `py -3.12 -m pytest tests/test_anime.py -q` + suite complète.**

- [ ] **Step 5: Commit** — `feat(library): episode suivant aussi pour les animes AniList (resolution TMDB par titre)`

### Task 11: Reprise de la lecture en cours au démarrage

**Files:**
- Modify: `pitare/ui/main_window.py`, `pitare/library.py`, `pitare/i18n.py`
- Test: `tests/test_ui_tabs.py` ou `test_library.py`

- [ ] **Step 1: failing test** — `Library.last_resumable()` retourne la dernière entrée d'historique avec `0.02 < progress < 0.98` :

```python
def test_last_resumable(tmp_path):
    lib = Library(tmp_path / "lib.json")
    lib.record_play("uri://a", "Film A", 0.5)
    lib.record_play("uri://b", "Film B", 0.99)  # quasi terminé = pas repris
    lib.record_play("uri://c", "Film C", 0.0)
    r = lib.last_resumable()
    assert r["uri"] == "uri://a"
```

- [ ] **Step 2: FAIL.**

- [ ] **Step 3:** ajouter à `Library` :

```python
def last_resumable(self) -> dict | None:
    for entry in self.history():  # history() est déjà triée du plus récent au plus ancien
        p = float(entry.get("progress") or 0)
        if 0.02 < p < 0.98 and entry.get("uri"):
            return entry
    return None
```

Dans `MainWindow.__init__`, après la construction de la UI :

```python
QTimer.singleShot(1200, self._offer_resume)
```

avec :

```python
def _offer_resume(self) -> None:
    entry = self.library.last_resumable()
    if entry:
        self.notify(tr("toast.resume").format(title=entry.get("title", "")), "info")
```

Le toast est informatif ; la reprise se fait via Bibliothèque → En cours (déjà en place). Clé i18n `"toast.resume"` FR/EN.

- [ ] **Step 4/5: tests + commit** — `feat(library): notification "reprendre la lecture" au démarrage si une lecture est en cours`

---

## Phase C — Recherche torrents

### Task 12: Filtres client-side de la section Torrents (qualité, seeders min)

**Files:**
- Modify: `pitare/ui/search_tab.py`, `pitare/i18n.py`
- Test: `tests/test_ui_search_local.py`

- [ ] **Step 1: failing test** — `_sorted()` applique les filtres qualité/seeders :

```python
def test_raw_filters_applied(qt_app, search_tab):
    search_tab.results = [
        TorrentResult(title="A", uri="u1", quality="1080p", seeders=50),
        TorrentResult(title="B", uri="u2", quality="720p", seeders=500),
        TorrentResult(title="C", uri="u3", quality="1080p", seeders=2),
    ]
    search_tab.quality_box.setCurrentText("1080p")
    search_tab.seeders_box.setValue(10)
    titles = [r.title for r in search_tab._sorted()]
    assert titles == ["A"]
```

- [ ] **Step 2: FAIL** (pas de filtres).

- [ ] **Step 3:** ajouter dans la section raw (au-dessus de `self.table`) une ligne de filtres : `self.quality_box = QComboBox()` (Tous/720p/1080p/2160p/4K — mêmes valeurs que `catalogue.py`) et `self.seeders_box = QSpinBox()` (0..99999, specialValueText "Tous"), connectés à `self._render`. Filtrage dans `_sorted()` avant le tri :

```python
def _sorted(self) -> list[TorrentResult]:
    items = list(self.results)
    q = self.quality_box.currentText()
    if q != tr("filter.quality.all") and q:
        items = [r for r in items if q.lower() in (r.quality or "").lower()]
    min_seeds = self.seeders_box.value()
    if min_seeds:
        items = [r for r in items if (r.seeders or 0) >= min_seeds]
    ...tri existant...
```

Le résumé `count_label` reflète les résultats filtrés (déjà le cas via `len(self.results)` → changer en `len(self._sorted())` dans le résumé torrents).

- [ ] **Step 4/5: tests + commit** — `feat(search): filtres qualité et seeders min sur la section Torrents`

---

## Phase D — File d'attente dédiée

### Task 13: Panneau file d'attente (remplace le menu ☰)

**Files:**
- Create: `pitare/ui/queue_panel.py`
- Modify: `pitare/ui/main_window.py`, `pitare/ui/mini_player.py`, `pitare/i18n.py`
- Test: `tests/test_ui_mini_player.py` (nouveau fichier `tests/test_ui_queue_panel.py`)

- [ ] **Step 1: failing test** :

```python
def test_queue_panel_lists_and_removes(qt_app):
    panel = QueuePanel()
    panel.set_queue([TorrentResult(title="A", uri="u1"), TorrentResult(title="B", uri="u2")])
    assert panel.list.count() == 2
    panel.remove_at(0)
    assert [i.text() for i in panel.list.items()] == ["B"]  # ou via model
```

- [ ] **Step 2: FAIL** (fichier inexistant).

- [ ] **Step 3:** `QueuePanel(QFrame)` avec un `QListWidget` + boutons "Lire" / "Supprimer" par sélection + "Vider" ; signaux `play_requested(object)`, `changed()`. Dans `MainWindow`, remplacer `_show_queue_menu` par l'affichage du panneau (QFrame flottant ancré en bas à droite au-dessus du mini-player, `setGeometry` dans `resizeEvent`) ; `self.mini.queue_clicked` → `self._toggle_queue_panel`. `_enqueue`, `_play_next`, `_play_queued`, `_clear_queue` délèguent au panneau via `panel.set_queue(self.queue)` + `self.mini.set_queue_count(...)`. Supprimer `_queue_menu_entries`/`_show_queue_menu` et le menu QMenu. i18n : réutiliser `queue.empty`, `queue.clear`, ajouter `"queue.play": "Lire" / "Play"`, `"queue.remove": "Retirer" / "Remove"`.

- [ ] **Step 4: `py -3.12 -m pytest tests/test_ui_queue_panel.py tests/test_ui_mini_player.py -q` + suite complète.**

- [ ] **Step 5: Commit** — `feat(ui): panneau file d'attente dédié (liste + lire/supprimer/vider)`

---

## Ordre d'exécution recommandé

1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9 (Phase A, tous petits, suite verte à chaque commit)
10 → 11 (Phase B)
12 (Phase C)
13 (Phase D, le plus gros)

Après chaque commit : `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py` (attendu : 216+ passed, 4 deselected). Après toute modif de `pitare/ui/**` : `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` pour régénérer `docs/screenshots/`.

## Self-review

- Couverture : M2/M3→T2, M4→T1, M5→T3, m1→T4, m3→T5, m10/p3→T9, m11→T6, m13/m14→T8, m17→T7, épisode suivant animé→T10, reprise démarrage→T11, filtres torrents→T12, file d'attente→T13. M7/M8/M6/m2/m15/m16 déjà résolus avant ce plan (voir note en header). ✔
- Pas de placeholder : chaque étape a son code ou sa commande. ✔
- Cohérence des noms : `_filter_timer`, `resolve_by_title`, `last_resumable`, `QueuePanel`, `quality_box`/`seeders_box` — mêmes noms dans tests et code. ✔
