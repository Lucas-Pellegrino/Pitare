# Unified Library Button Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remplacer les 3 boutons d'ajout à la bibliothèque (favori local / suivi local / bibliothèque daemon) par un seul bouton bookmark qui fait uniquement `POST`/`DELETE /api/library/{kind}/{tmdb_id}` (daemon = source de vérité), avec un cache local read-only de la liste daemon.

**Architecture:** Nouveau module `pitare/daemon/library_cache.py` (cache JSON read-only). `media_detail_page.py` n'a plus qu'un bouton `lib_btn` (bookmark) piloté par `extra["in_library"]` (déjà renvoyé par le daemon) et les appels `library_add`/`library_remove`. `library.py` perd les flags `favorite`/`tracking`. `library_view.py` fusionne les sections Favoris/Suivi en « Ma bibliothèque » alimentée par le cache + `library_list`. i18n fr+en mis à jour, parité testée.

**Tech Stack:** PySide6 (Qt Widgets), pytest + QTest (offscreen), i18n interne (`pitare/i18n.py`), daemon Elementum via `pitare/daemon/client.py`.

Spec de référence : `docs/superpowers/specs/2026-12-17-unified-library-button-design.md`

Règles projet : pytest uniquement en background chunké (~6 groupes, logs dans `C:\Users\hz230\.vibe\tmp\*.log`) ; `py -3.12` pour lancer python ; i18n fr+en obligatoires avec parité testée ; commit après chaque tâche.

---

### Task 1: Cache daemon de la bibliothèque (`DaemonLibraryCache`)

**Files:**
- Create: `pitare/daemon/library_cache.py`
- Create: `tests/test_daemon_library_cache.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_daemon_library_cache.py
import json
from pitare.daemon.library_cache import DaemonLibraryCache

def test_cache_roundtrip(tmp_path):
    c = DaemonLibraryCache(tmp_path / "lib_daemon.json")
    assert not c.is_in("movies", 550)
    c.set("movies", 550, True)
    assert c.is_in("movies", 550)
    c.set("movies", 550, False)
    assert not c.is_in("movies", 550)

def test_cache_persists_and_offline_fallback(tmp_path):
    p = tmp_path / "lib_daemon.json"
    c = DaemonLibraryCache(p)
    c.set("shows", 1399, True)
    c.save()
    c2 = DaemonLibraryCache(p)  # recharge depuis le disque
    assert c2.is_in("shows", 1399)
    assert c2.fetched_at > 0

def test_refresh_from_client(tmp_path):
    class FakeClient:
        def library_list(self, kind, page=1):
            from pitare.daemon.client import TorrentResult
            if page > 1:
                return []
            return [TorrentResult(uri="", title="Fight Club", media_type="movie",
                                  extra={"tmdb_id": 550})]
    c = DaemonLibraryCache(tmp_path / "c.json")
    n = c.refresh(FakeClient())
    assert n == 1 and c.is_in("movies", 550)
```

- [ ] **Step 2:** `py -3.12 -m pytest tests/test_daemon_library_cache.py -x -q` → FAIL (module inexistant)

- [ ] **Step 3: Implement** `pitare/daemon/library_cache.py` :

```python
"""Cache local read-only de la bibliothèque Elementum (daemon = source de vérité)."""
import json, time
from pathlib import Path

KINDS = ("movies", "shows")

class DaemonLibraryCache:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.data: dict = {"movies": [], "shows": [], "fetched_at": 0}
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            for k in KINDS:
                if isinstance(raw.get(k), list):
                    self.data[k] = [int(x) for x in raw[k]]
            self.data["fetched_at"] = int(raw.get("fetched_at") or 0)
        except Exception:
            pass  # cache absent/corrompu -> vide (fail-open)

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data), encoding="utf-8")
        except Exception:
            pass

    def is_in(self, kind: str, tmdb_id: int) -> bool:
        return int(tmdb_id) in self.data.get(kind, [])

    def set(self, kind: str, tmdb_id: int, on: bool) -> None:
        ids = self.data.setdefault(kind, [])
        tid = int(tmdb_id)
        if on and tid not in ids:
            ids.append(tid)
        elif not on and tid in ids:
            ids.remove(tid)
        self.save()

    @property
    def fetched_at(self) -> int:
        return self.data["fetched_at"]

    def refresh(self, client) -> int:
        """Recharge toutes les pages movies+shows depuis le daemon. Retourne le nb d'entrées."""
        total = 0
        for kind in KINDS:
            ids: list[int] = []
            page = 1
            while True:
                batch = client.library_list(kind, page=page)
                if not batch:
                    break
                for r in batch:
                    tid = int((r.extra or {}).get("tmdb_id") or 0)
                    if tid:
                        ids.append(tid)
                page += 1
            self.data[kind] = sorted(set(ids))
            total += len(self.data[kind])
        self.data["fetched_at"] = int(time.time())
        self.save()
        return total
```

- [ ] **Step 4:** `py -3.12 -m pytest tests/test_daemon_library_cache.py -x -q` → PASS
- [ ] **Step 5:** Commit `feat: cache local read-only de la bibliothèque daemon`

---

### Task 2: Supprimer les flags favorite/tracking de `library.py`

**Files:**
- Modify: `pitare/library.py` (lignes ~179-219 : `_set_work_flag`, `set_favorite`, `_alias_keys` reste utilisé ailleurs, `is_favorite_key`, `set_tracking`, `is_tracking`)
- Modify: `tests/test_library.py` (retirer/reécrire les tests des flags)

- [ ] **Step 1:** Dans `tests/test_library.py`, supprimer les tests utilisant `set_favorite`/`set_tracking`/`is_favorite_key`/`is_tracking` (lignes ~71-77, 119-129, 209-217) et ajouter :

```python
def test_no_favorite_tracking_flags(tmp_path):
    lib = Library(tmp_path / "lib.json")
    assert not hasattr(lib, "set_favorite")
    assert not hasattr(lib, "is_favorite_key")
    assert not hasattr(lib, "set_tracking")
    assert not hasattr(lib, "is_tracking")
```

- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3:** Dans `library.py`, supprimer `_set_work_flag`, `set_favorite`, `is_favorite_key`, `set_tracking`, `is_tracking`. **Conserver `_alias_keys`** (encore utilisé par `mark_episode_watched`, `next_unwatched_episode`, `work_watched`). Ne PAS toucher au reste.
- [ ] **Step 4:** `py -3.12 -m pytest tests/test_library.py -x -q` → PASS (les autres tests du fichier ne doivent pas toucher aux flags supprimés — vérifier en run ; si un test restant casse, le réécrire sans les flags)
- [ ] **Step 5:** Commit `refactor: suppression des flags favorite/tracking du stockage local`

---

### Task 3: Page détail — un seul bouton bibliothèque

**Files:**
- Modify: `pitare/ui/media_detail_page.py`
- Modify: `tests/test_ui_detail_library.py`

Changements exacts dans `media_detail_page.py` :

1. Signaux (lignes 101-102) : supprimer `favorite_toggled` et `tracking_toggled`.
2. `__init__` : supprimer la création de `fav_btn` (lignes 146-152) et `track_btn` (153-159). Remplacer `lib_daemon_btn` par `lib_btn` avec icône **bookmark** :
```python
self.lib_btn = QPushButton(ui_icons.icon("bookmark", 16, _tokens(self._theme)["text"]), "")
self.lib_btn.setObjectName("secondary")
self.lib_btn.setCheckable(True)
self.lib_btn.setToolTip(tr("detail.add_to_library"))
self.lib_btn.setProperty("iconOnly", True)
self.lib_btn.setFixedSize(36, 36)
self.lib_btn.toggled.connect(self._toggle_daemon_library)
```
3. Ligne 205 : `for _btn in (self.lib_btn, self.trailer_btn, self.watched_btn):`
4. Lignes 658-659 (`_retint` ou similaire) : supprimer les références `fav_btn`/`track_btn`, ne garder que `lib_btn` bookmark.
5. Supprimer `_emit_library_signal` et `_update_library_buttons` ; renommer `_update_daemon_library_button` → `_update_library_button` et l'adapter :
   - actif si `tmdb_id` présent ; sinon désactivé + tooltip `tr("detail.library_needs_tmdb")`
   - coché = `extra.get("in_library")` ; tooltip add/remove
6. Badge hero : `self.hero.set_lib_badge(tr("detail.in_library") if in_lib else "")`. Supprimer la logique favori/suivi/progression du badge (la progression reste gérée ailleurs si déjà le cas — vérifier `_render` autour de la ligne 824).
7. Garder `_toggle_daemon_library` (POST/DELETE) en le renommant `_toggle_library`, et y mettre à jour aussi le cache daemon si disponible (voir Task 5 pour le wiring MainWindow ; ici juste garder l'appel client + rollback existants).
8. `self.library = None` (ligne 123) peut rester (référencé ailleurs ?) — vérifier ; sinon supprimer.

Tests `tests/test_ui_detail_library.py` : réécrire pour le bouton unique :
```python
def test_single_library_button_toggles_daemon(...):
    # un seul bouton checkable présent dans le hero
    # clic -> client.library_add appelé (mock), bouton coché
    # re-clic -> client.library_remove appelé, bouton décoché
def test_button_disabled_without_tmdb(...):
    # sans tmdb_id : bouton désactivé, tooltip = detail.library_needs_tmdb
```
Supprimer tous les tests fav_btn/track_btn/favorite_toggled/tracking_toggled.

- [ ] Steps TDD : test fail → impl → pass (`py -3.12 -m pytest tests/test_ui_detail_library.py -x -q`) → commit `feat: un seul bouton bibliothèque (daemon) sur la page détail`

---

### Task 4: main_window.py — nettoyage des signaux favoris/suivi

**Files:**
- Modify: `pitare/ui/main_window.py` (lignes 237-238, 816-831)
- Modify: `tests/test_ui_shortcuts.py` (lignes ~408, ~497 utilisent `set_tracking`)

- [ ] Supprimer `self.detail_page.favorite_toggled.connect(...)` et `tracking_toggled.connect(...)`.
- [ ] Supprimer les méthodes `_toggle_favorite` et `_toggle_tracking`.
- [ ] Dans `test_ui_shortcuts.py`, remplacer `window.library.set_tracking(...)` par un équivalent qui plante le nouveau mécanisme (cache daemon ou rien si le test porte sur autre chose — lire le test et l'adapter au nouveau modèle).
- [ ] Run `py -3.12 -m pytest tests/test_ui_shortcuts.py -x -q` → PASS → commit

---

### Task 5: Vue Bibliothèque — section « Ma bibliothèque » (daemon) + menu contextuel simplifié

**Files:**
- Modify: `pitare/ui/library_view.py`
- Modify: `tests/test_ui_library_view.py`

Changements :
1. `SECTION_KEYS = ("ongoing", "library", "watched", "torrents", "history")` (ligne 40).
2. `_entries()` : remplacer `favorites`/`tracking` par `library` = œuvres du cache daemon (`DaemonLibraryCache`) résolues via `client.library_list` (métadonnées déjà en `TorrentResult`) ; fallback cache si daemon éteint. Les œuvres sans métadonnées TMDB (torrents bruts) restent dans « torrents ».
3. Onglets/sections UI : remplacer les intitulés Favoris/Suivi par `tr("library.section.library")`.
4. Menu contextuel `_context_actions_for` (lignes ~455-477) : supprimer `add_fav`/`remove_fav`/`track`/`untrack` ; ajouter une seule action `remove_from_library` (`tr("library.ctx.remove_from_library")`) quand l'œuvre est dans le daemon → `client.library_remove(kind, tmdb_id)` + `cache.set(kind, tmdb_id, False)` + `refresh()`.
5. `_set_flag` supprimé.
6. Le `LibraryView` reçoit le cache daemon en paramètre (ou le construit depuis `default_config_dir()`).

Tests `tests/test_ui_library_view.py` : réécrire les tests de sections (lignes ~63-160, 300-398) pour la nouvelle section `library` alimentée par un faux cache/faux client ; supprimer les tests favori/suivi.

- [ ] TDD → `py -3.12 -m pytest tests/test_ui_library_view.py -x -q` → commit `feat: vue Bibliothèque — section unique « Ma bibliothèque » depuis le daemon`

---

### Task 6: i18n fr + en

**Files:**
- Modify: `pitare/i18n.py`

- Nouvelles clés fr : `detail.library_needs_tmdb` (« Nécessite une correspondance TMDB »), `detail.in_library` (« Dans ma bibliothèque »), `library.section.library` (« Ma bibliothèque »), `library.ctx.remove_from_library` (« Retirer de ma bibliothèque »), `detail.library_offline` (« Daemon indisponible — lecture seule »). Réutiliser `detail.add_to_library` / `detail.remove_from_library` existants en retirant le suffixe « (daemon) ».
- Supprimer les clés devenue inutiles : `detail.favorite`, `detail.tracking`, `library.section.favorites`, `library.section.tracking`, `library.ctx.add_fav`, `library.ctx.remove_fav`, `library.ctx.track`, `library.ctx.untrack`, `detail.lib_badge.*` si plus utilisés.
- Mêmes ajouts/suppressions côté en. **Parité fr=en** vérifiée par le test i18n existant (`py -3.12 -m pytest tests/test_i18n*.py -x -q` — trouver le bon fichier).
- [ ] Commit `i18n: clés bouton bibliothèque unifié (fr+en)`

---

### Task 7: Nettoyage des tests restants

**Files:**
- Modify: `tests/test_ui_media_detail.py` (lignes 428, 453, 818 : `fav_btn`/`track_btn` → `lib_btn`)
- Modify: `tests/test_ui_catalogue.py`, `tests/test_ui_thumbnails.py` (vérifier qu'aucun test ne dépend des flags supprimés ; `in_library` sur les vignettes vient déjà de `extra`, donc aucun changement attendu — à confirmer)

- [ ] Run ciblé de chaque fichier → commit `test: nettoyage références favori/suivi`

---

### Task 8: Vérification globale

- [ ] Lancer pytest en background chunké (~6 groupes, logs `C:\Users\hz230\.vibe\tmp\*.log`), ex. :
  `tools.process.start` avec `py -3.12 -m pytest tests/test_daemon_library_cache.py tests/test_library.py tests/test_i18n.py -q > C:\Users\hz230\.vibe\tmp\g1.log 2>&1` puis groupes UI.
- [ ] Tous les groupes au vert.
- [ ] Si `pitare/ui/**` a changé : régénérer les captures `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` et committer.
- [ ] Commit final éventuel + résumé.
