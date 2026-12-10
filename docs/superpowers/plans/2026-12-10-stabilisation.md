# Stabilisation Implementation Plan (post AUDIT-3)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Corriger tous les P0 de `docs/AUDIT-3.md` (crashs natifs, perte de données, réseau bloquant dans l'UI, WCAG A) puis les P1 rapides, sans casser les 295 tests existants.

**Architecture:** Fixes chirurgicaux fichier par fichier, dans l'ordre : (1) threads — jamais de `terminate()`, annulation coopérative partout ; (2) fichiers — lock + écriture atomique + validation au load ; (3) QPixmap uniquement thread GUI ; (4) appels réseau > 1 s hors du thread UI (worker léger réutilisable) ; (5) UI P0 (clavier, contraste, focus, confirmations) ; (6) P1 rapides ; (7) i18n ; (8) CI/docs. Chaque tâche = tests verts avant commit.

**Tech Stack:** Python 3.12, PySide6 (offscreen), `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py`.

## Ordre des tâches (ne pas réordonner : chaque commit doit être vert)

---

### Task 1 (P0-C1): Bannir `QThread.terminate()` — annulation coopérative partout

**Files:** Modify `pitare/ui/main_window.py`, `pitare/ui/media_detail_page.py`, `pitare/ui/catalogue.py`, `pitare/ui/anime_tab.py`, `pitare/daemon/client.py`

Pattern de remplacement (déjà bon dans `search_tab._cancel_workers`) : poser `worker.cancelled = True`, déconnecter les signaux, garder la ref dans un graveyard, `wait()` borné sans terminate.

- [ ] **Step 1:** Dans chaque `_stop_worker`/`_stop_play_workers`/`stop()` concerné, remplacer :

```python
# AVANT (danger) :
worker.terminate(); worker.wait(2000)
# APRÈS :
if worker is not None:
    worker.cancelled = True
    try:
        worker.done.disconnect()
        worker.failed.disconnect()
    except (TypeError, RuntimeError):
        pass
    self._graveyard.append(worker)  # ref gardée jusqu'à la fin réelle du thread
    worker.finished.connect(lambda w=worker: self._drop_from_graveyard(w))
    worker.wait(5000)  # borné ; le thread a ses propres timeouts HTTP
```

Appliquer à : `main_window.py:404-406` (`_stop_play_workers`), `media_detail_page.py:434-436`, `catalogue.py:243-245` (`stop()`), `anime_tab.py:304-306`. Ajouter `_graveyard` + `_drop_from_graveyard` là où manquant (copier depuis `search_tab.py:388-405`).

- [ ] **Step 2:** `client.py` `streams_progressive_multi` : ajouter un `threading.Event` d'annulation propagé aux threads internes, `join()` sans timeout (les threads ont leurs timeouts HTTP), et ne pas émettre `streams_cb` après annulation :

```python
def streams_progressive_multi(self, title, season, episode, alt_titles=(), absolute=None, progress_cb=None, streams_cb=None, cancel_event=None):
    ...
    def _run(q):
        try:
            partial = self.streams_progressive(q, season=season, episode=episode, absolute=absolute, progress_cb=progress_cb)
        except Exception as exc:
            with lock: errors.append(str(exc))
            return
        with lock:
            if cancel_event is not None and cancel_event.is_set():
                return  # ne rien émettre après annulation
            new = [s for s in partial if s.info_hash not in seen]
            seen.update(s.info_hash for s in new)
        if new and streams_cb is not None and not (cancel_event and cancel_event.is_set()):
            streams_cb(new)
    ...
    for t in threads: t.join()  # sans timeout : les threads ont timeout HTTP interne
```

- [ ] **Step 3:** Test : `tests/test_daemon_client.py` — cancel_event posé avant appel → aucun `streams_cb` émis, retour propre. Test UI : `main_window._stop_play_workers` avec un worker fake bloqué → pas de `terminate()` appelé (spy), graveyard peuplé.
- [ ] **Step 4:** Suite verte → commit `fix: jamais de QThread.terminate() — annulation coopérative + join propre`.

### Task 2 (P0-C2/C4): Fichiers — lock + atomique + validation au load

**Files:** Modify `pitare/library.py`, `pitare/config.py`, `pitare/anime.py`

- [ ] **Step 1:** `library.py` : ajouter `self._lock = threading.Lock()` dans `__init__` ; `save()` devient :

```python
def save(self) -> None:
    import json as _json, os as _os
    with self._lock:
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(_json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)  # atomique
```

et `load()` :

```python
def load(self) -> None:
    try:
        raw = json.loads(self.path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return  # défauts
    if not isinstance(raw, dict):
        return  # JSON valide mais pas un objet : défauts plutôt que crash
    for key in ("history", "works", "favorites", "watched"):
        v = raw.get(key)
        if isinstance(v, (dict, list)):
            self.data[key] = v
```

Toutes les méthodes mutantes (`record_play`, `set_favorite`, …) appellent `save()` sous le même lock (déjà le cas via save ; le lock couvre mutate+save si on wrappe les deux — wrappee chaque méthode publique avec `with self._lock:` autour de la mutation + `self.save()` interne sans re-lock → factoriser `_save_locked()`).

- [ ] **Step 2:** `config.py` `save_settings` : même écriture atomique (`tmp` + `os.replace`). `load_settings` : wrapper de validation :

```python
def load_settings(path=None):
    ...
    try:
        return Settings(**values)
    except TypeError:
        return Settings()
    # + coercition ciblée :
    for int_field in ("daemon_port",):
        if int_field in values and not isinstance(values[int_field], int):
            try: values[int_field] = int(values[int_field])
            except (TypeError, ValueError): values.pop(int_field)
    if not isinstance(values.get("window_geometry", ""), str):
        values.pop("window_geometry", None)
```

- [ ] **Step 3:** `anime.py` `TmdbResolver` : lock + atomique pour `tmdb_cache.json` (même pattern).
- [ ] **Step 4:** Tests : `tests/test_library.py` (load non-dict → défauts ; save atomique → pas de `.tmp` restant ; concurrence simulée : 2 threads record_play → fichier valide), `tests/test_config.py` (settings.json avec `daemon_port: "abc"` → défaut ; `window_geometry: 123` → ignoré). Suite verte → commit `fix: library/settings/cache — lock + écriture atomique + validation au load`.

### Task 3 (P0-C3): QPixmap uniquement dans le thread GUI

**Files:** Modify `pitare/ui/thumbnails.py`

- [ ] **Step 1:** `_FetchTask.run` émet les bytes, pas un QPixmap :

```python
class _FetchTask(QRunnable):
    def __init__(self, key, url, cache_path, signals):
        ...
    def run(self):
        # PAS de QPixmap ici (thread pool) : on émet les bytes
        ...
        self.signals.done.emit(self.key, data_bytes)  # bytes ou None
```

`ThumbnailLoader._on_done` (thread GUI) construit le QPixmap : `pix = QPixmap(); pix.loadFromData(data); pix = pix.scaled(...)` puis `self.loaded.emit(key, pix)`.

- [ ] **Step 2:** Test `tests/test_ui_thumbnails.py` adapté (signal done porte des bytes). Suite verte → commit `fix: QPixmap construit uniquement dans le thread GUI (thumbnails)`.

### Task 4 (P0-C5): Appels réseau hors du thread UI

**Files:** Modify `pitare/ui/main_window.py`, `pitare/ui/downloads_view.py`, `pitare/ui/settings_view.py`, `pitare/app.py`, `pitare/daemon/client.py`

- [ ] **Step 1:** `client.py` : timeouts différenciés par défaut pour les appels de polling — ajouter une méthode légère :

```python
def _get_fast(self, path, params=None):
    return self._get(path, params, timeout=(2.0, 5.0))  # connect 2 s, read 5 s
```

et utiliser `_get_fast` dans `ping()`, `health()`, `status()`, `list_providers()` (garde `_get` 30 s pour search/streams/play).

- [ ] **Step 2:** Worker léger réutilisable dans `main_window.py` :

```python
class _PollWorker(QThread):
    done = Signal(object)
    def __init__(self, fn):
        super().__init__(); self._fn = fn; self.cancelled = False
    def run(self):
        try:
            if not self.cancelled: self.done.emit(self._fn())
        except Exception as exc:
            if not self.cancelled: self.done.emit(exc)
```

`_refresh_daemon_label` et `_poll_status` lancent ce worker au lieu d'appeler en direct (guard : ne pas relancer si un poll est en cours). `downloads_view` idem pour `client.status()`. `settings_view.showEvent` → `refresh_daemon_providers` via worker (désormais `_get_fast` + worker).

- [ ] **Step 3:** `settings_view._on_burst` : déplacer `ensure_burst(...)` dans un QThread (pattern `_RestartWorker`), garder le `processEvents()` hors du thread UI. `app.py` : `manager.ensure_running()` + `apply_provider_policy` après `window.show()` dans un worker de démarrage (toast de résultat), plus hash de `extract_bundled_daemon` en cache (taille+mtime) ou dans le worker.
- [ ] **Step 4:** `player.py` Windows : timeout sur la lecture IPC mpv (lire dans un thread avec `select`/overlapped, ou `ReadFile` via `ctypes` avec timeout) — au minimum : lancer la lecture dans un daemon thread et ne pas bloquer le GUI (le `get_property` appelé depuis `_poll_status` passe alors par le worker du Step 2).
- [ ] **Step 5:** Tests : poll workers émettent, pas d'appel bloquant dans le thread UI (spy sur client.health appelé depuis worker). Suite verte → commit `fix: appels réseau de polling hors du thread UI + timeouts connect/read séparés`.

### Task 5 (P0-C6/C7): Fermeture propre + workers `except Exception`

**Files:** Modify `pitare/ui/main_window.py`, `pitare/ui/media_detail_page.py`, `pitare/ui/catalogue.py`

- [ ] **Step 1:** `main_window.closeEvent` : appeler `self._on_stop()` best-effort avant de sauver :

```python
try:
    self._on_stop()  # arrête le lecteur + stop_playback côté daemon
except Exception:
    pass
```

- [ ] **Step 2:** Dans `_FetchWorker.run` (media_detail_page) et `_ListWorker.run` (catalogue), remplacer `except DaemonError` par `except Exception as exc: self.failed.emit(str(exc))` (garder DaemonError en premier si message spécifique souhaité).
- [ ] **Step 3:** Tests + suite → commit `fix: fermeture propre (player + session daemon) et workers qui émettent toujours failed`.

### Task 6 (P0-U1..U4): UI — clavier, contraste, focus, confirmations

**Files:** Modify 7 vues + `pitare/ui/theme.py` + `pitare/ui/tokens.py` + `pitare/ui/library_view.py` + `pitare/ui/downloads_view.py` + `pitare/ui/queue_panel.py` + `pitare/i18n.py`

- [ ] **Step 1 (U1):** connecter aussi l'activation clavier aux mêmes handlers que `clicked` : dans `search_tab.py` (grilles + home), `catalogue.py`, `anime_tab.py`, `library_view.py`, `media_detail_page.py`, `episode_dialog.py` ajouter `grid.itemActivated.connect(self._on_xxx)` à côté de `clicked`.
- [ ] **Step 2 (U2):** `tokens.py` : `DARK_TOKENS["danger"]` `#F87171` → `#DC2626` (blanc 4.83:1). Pill daemon online : texte `#0A0C10` sur `ok` (theme.py QSS `QPushButton#daemonPill { color: #0A0C10; }` quand online ; garder blanc sur danger).
- [ ] **Step 3 (U3):** `theme.py` : `QCheckBox:focus { border: 2px solid <accent>; border-radius: 4px; }`, `QSlider:focus::handle { background: <accent>; }` (au lieu de supprimer).
- [ ] **Step 4 (U4):** `QMessageBox.question` avant : `_delete_card` (library_view, avec nom de l'œuvre), `_action("delete")` (downloads_view), `clear` (queue_panel si > 3 items). Clés i18n `confirm.delete.*` FR/EN.
- [ ] **Step 5:** Tests : contraste recalculé dans `test_design_tokens.py` (danger ≥ 4.5:1, pill ≥ 4.5:1) ; activation clavier via `QTest.keyClick(grid, Qt.Key_Return)` ; confirmation patchée. Suite + captures → commit `fix(ui): clavier sur toutes les grilles, contraste WCAG A (danger/pill), focus visible, confirmations destructives`.

### Task 7 (P1 rapides UI)

**Files:** `settings_view.py`, `media_detail_page.py`, `library_view.py`, `downloads_view.py`, `catalogue.py`, `search_tab.py`, `main_window.py`, `media_detail_page` streams vides

- [ ] **Step 1:** `settings_view.py:160` : remettre `Qt.ItemFlag.ItemIsUserCheckable` sur les items légaux (supprimer le `& ~ItemIsUserCheckable`).
- [ ] **Step 2:** `media_detail_page.py:109,113,119` : `tokens(self._theme)` au lieu de `tokens("dark")`.
- [ ] **Step 3:** `library_view.py` : hauteur grille = `rows * (CARD_SIZE.height()+20)` au lieu de `setFixedHeight` 1 ligne (pattern `search_tab._adjust_heights`).
- [ ] **Step 4:** `downloads_view.py` : `setObjectName("danger")` APRÈS la boucle qui pose `secondary`.
- [ ] **Step 5:** `library_view._on_thumbnail` : conserver `progress`/badge du work (stockés dans le UserRole) et les repasser à `compose_card`.
- [ ] **Step 6:** `main_window._on_escape`/espace : `isinstance(focus, QAbstractButton)` → return (Espace ne toggle pas la lecture quand un bouton a le focus).
- [ ] **Step 7:** filtre qualité : normaliser `2160p`/`4K` → `"4K"` à l comparatif (`q.lower() in r.quality.lower()` → set `{"4k","2160p","2160"}` si q=="4K").
- [ ] **Step 8:** retry : `error_label + retry_btn` dans search_tab/catalogue/anime (pattern `media_detail_page.py:226-234`) ; badge « 1/3 source en échec ».
- [ ] **Step 9:** fiche détail : état « Aucun stream » quand `streams == []` en ready (clé `detail.no_streams` FR/EN) ; idem saisons vides.
- [ ] **Step 10:** Tests + suite + captures → commit `fix(ui): P1 rapides — providers légaux cochables, icônes light, grille library, danger, progress vignette, espace, 4K, retry, empty streams`.

### Task 8: i18n — textes en dur + accents FR + clés manquantes

**Files:** Modify `pitare/i18n.py` + les fichiers listés dans le rapport UI §P2-1

- [ ] **Step 1:** Remplacer les textes en dur par des clés `tr(...)` : `main_window.py` (QMessageBox/statusBar), `media_detail_page.py:323` (`detail.episode_label`), `episode_dialog.py:49`, `search_tab.py:625`, `downloads_view.py` (ETA + Ko/s via `format_size`), `settings_view.py` (`player_choice` labels, `dark/light`, `comfortable/compact`, `fr/en` → clés), `anime_tab.py:150,286` (traduction enums/genres ou affichage brut documenté), `toasts.py:76` (`toast.close`), ajouter `mini.seek`.
- [ ] **Step 2:** Corriger les accents manquants dans tout le catalogue FR (« Telechargements » → « Téléchargements », etc.).
- [ ] **Step 3:** `test_i18n.py` : parité + scan des literals FR dans `pitare/ui/*.py` (le scan existe déjà — le faire passer à 0).
- [ ] **Step 4:** Suite → commit `i18n: textes en dur remplacés par des clés, accents FR corrigés`.

### Task 9: CI + packaging + docs

**Files:** Create `.github/workflows/test.yml` ; Modify `scripts/build_deb.sh`, `scripts/build_windows.bat`, `scripts/build_appimage.sh`, `.github/workflows/screenshots.yml`, `.gitignore`, `pyproject.toml`, `pitare/__init__.py`, `README.md`, `docs/HANDOFF.md`; Create `CHANGELOG.md`

- [ ] **Step 1:** `test.yml` : ubuntu-24.04, setup-python 3.12, deps Qt système (`libgl1 libegl1 libxkbcommon0 libdbus-1-3 libfontconfig1 fonts-dejavu-core`), `pip install -e ".[test]"`, `QT_QPA_PLATFORM=offscreen py -m pytest -q` (plus de deselect : test_player_ipc est mocké). Sur push + PR.
- [ ] **Step 2:** Supprimer les appels à `fetch_elementum.py` dans les 3 scripts ; les .deb embarquent l'artefact CI du daemon patché (`build/bin/elementum-<arch>`) ; ajouter jobs `daemon-linux-amd64`/`daemon-linux-arm64` dans `build-packages.yml` (même procédure que windows : git apply patches + make). `build_appimage.sh` : brancher ou supprimer.
- [ ] **Step 3:** `screenshots.yml` : fallback push branche `chore/screenshots-auto` + `gh pr create` si create-pull-request échoue ; élargir path filters (`pitare/i18n.py`, `theme.py`, `tokens.py`).
- [ ] **Step 4:** `.gitignore` : retirer `*.spec` ; `pitare.spec` devient la source unique (fusionner les flags du .bat : add-data mpv, hiddenimports, icon, version resource). `pyproject.toml` : bornes sup pour les deps ; `pitare/__init__.py` : `__version__` lu depuis importlib.metadata. `CHANGELOG.md` + guard tag==version dans le workflow release + SHA256SUMS.
- [ ] **Step 5:** README/HANDOFF à jour (port 65220, plus d'updater, commande pytest exacte, 295 tests, v0.3.0).
- [ ] **Step 6:** Commit `ci: workflow tests, build deb avec daemon patché, spec versionné, docs à jour`.

### Task 10: Vérification finale

- [ ] Suite complète verte, captures régénérées, exe rebuild, push.

---

## Self-Review

- Chaque P0 de AUDIT-3 a une tâche : C1→T1, C2/C4→T2, C3→T3, C5→T4, C6/C7→T5, U1-U4→T6, T1-T3→T9. P1 rapides → T7, i18n → T8.
- Ordre imposé : chaque tâche commite seule avec suite verte.
- Pas de placeholder : les patterns de code sont donnés ; les détails fins (noms exacts de signaux) sont à recopier depuis les fichiers cités.

## Execution Handoff

Plan saved to `docs/superpowers/plans/2026-12-10-stabilisation.md`. Execution **inline native** — say « vas y » (ou « vas y task N » pour une tranche).
