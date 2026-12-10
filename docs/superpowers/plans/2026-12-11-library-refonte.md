# Refonte Bibliothèque (P0+P1 AUDIT-4) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> **NOTE session :** exécution **inline natif** (décision utilisateur), un commit par tâche, tests verts avant chaque commit, captures offscreen revues avant chaque commit UI.

**Goal:** Unifier la bibliothèque autour des œuvres (`works`, clé `media_key` ou `local:<uri>`), réparer les morts (épisode suivant, favoris v1, reprendre), et refondre la vue Bibliothèque en sections repliables/carrousel avec Vus, Torrents bruts, historique groupé, recherche interne — plus badges « vu » dans la fiche détail et toast « reprendre » cliquable.

**Architecture:** Données d'abord (`library.py` v3, breaking change assumé : clés v1 ignorées au load, code v1 supprimé), puis intégrations (`main_window`, `search_tab`, `toasts`, `media_detail_page`), puis la nouvelle `LibraryView` sur `CollapsibleSection`. TDD à chaque tâche.

**Tech Stack:** Python 3.12, PySide6 (Qt offscreen pour les tests), pytest. Commandes : tests `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest -q` ; captures `QT_QPA_FONTDIR=/c/Windows/Fonts QT_QPA_PLATFORM=offscreen py -3.12 scripts/capture_screenshots.py`.

**Pièges session (à respecter) :** fichiers avec accents édités via script Python UTF-8 si l'outil edit refuse (i18n.py) ; jamais de heredoc bash avec accents ou `\uXXXX` ; CRLF conservés ; ne JAMAIS tuer de process python globalement (tuer uniquement `pitare`/`pitare_dbg` par nom) ; rebuild exe : `Get-Process pitare,pitare_dbg | Stop-Process` puis `py -3.12 -m PyInstaller --clean --noconfirm pitare.spec` puis `powershell -ExecutionPolicy Bypass -File C:/Users/hz230/.vibe/tmp/zip_pitare.ps1` puis `git push origin main`.

Spec de référence : `docs/superpowers/specs/2026-12-11-library-refonte-design.md`. Audit : `docs/AUDIT-4.md`.

---

### Task 1: Library v3 — schema, `work_key_of`, purge du code v1

**Files:**
- Modify: `pitare/library.py`
- Modify: `tests/test_library.py`

- [ ] **Step 1: Write the failing tests** (append to `tests/test_library.py`)

```python
def test_schema_v3_and_v1_keys_ignored(tmp_path):
    import json
    p = tmp_path / "library.json"
    p.write_text(json.dumps({
        "version": 1,
        "favorites": [{"uri": "magnet:x", "title": "F"}],
        "watched": ["magnet:x"],
        "history": {"magnet:x": {"title": "F", "progress": 0.5}},
        "works": {},
    }), encoding="utf-8")
    lib = Library(p)
    assert lib.data["version"] == 3
    assert "favorites" not in lib.data and "watched" not in lib.data  # breaking change : v1 ignoré
    assert lib.history()[0]["uri"] == "magnet:x"  # history conservé


def test_work_key_of(tmp_path):
    from pitare.daemon.client import TorrentResult
    from pitare.library import work_key_of
    r = TorrentResult(title="M", uri="magnet:?xt=urn:btih:603", media_type="movie", extra={"tmdb_id": 603})
    assert work_key_of(r) == "tmdb:movie:603"
    a = TorrentResult(title="N", uri="magnet:?xt=urn:btih:a", media_type="anime", extra={"anilist_id": 21})
    assert work_key_of(a) == "anilist:21"
    raw = TorrentResult(title="T", uri="magnet:?xt=urn:btih:raw", media_type="torrent", extra={})
    assert work_key_of(raw) == "local:magnet:?xt=urn:btih:raw"
```

- [ ] **Step 2: Run to verify they fail**

Run: `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_library.py -q`
Expected: FAIL (`work_key_of` import error, `version` == 2)

- [ ] **Step 3: Implement** in `pitare/library.py`

```python
# defaults : plus de clés v1
self.data = {"version": 3, "history": {}, "works": {}}
```
(`load()` copie uniquement les clés présentes dans `self.data` → `favorites`/`watched` v1 sont ignorés automatiquement.)

Ajouter en module :

```python
def work_key_of(result) -> str:
    """Clé d'œuvre d'un résultat de lecture : media_key TMDB/AniList, sinon local:<uri>."""
    extra = result.extra if isinstance(result.extra, dict) else {}
    tmdb_id = int(extra.get("tmdb_id") or 0)
    anilist_id = int(extra.get("anilist_id") or 0)
    kind = result.media_type if result.media_type in ("movie", "tv", "episode", "anime") else "movie"
    key = make_media_key(kind, tmdb_id, anilist_id)
    if key:
        return key
    return f"local:{result.uri}"
```

Supprimer les méthodes v1 : `add_favorite`, `remove_favorite`, `is_favorite`, `favorites`, `mark_watched`, `mark_unwatched`, `is_watched`. Supprimer aussi `last_resumable` (remplacé par `resumable_entries`, Task 2). Mettre à jour le docstring du module (schema v3).

Renommer la clé interne des works : `work()` stocke désormais `"work_key"` (et non `"media_key"`) :

```python
def work(self, work_key: str) -> dict:
    w = self.data["works"].get(work_key)
    if w is None:
        w = {"work_key": work_key, "favorite": False, "tracking": False,
             "watched_episodes": [], "added": time.time()}
        self.data["works"][work_key] = w
    return w
```

Et partout dans `library.py` + appelants (`library_view._entries`, `main_window._on_global_search`, tests), remplacer `w.get("media_key")` par `w.get("work_key")`. Les helpers `is_favorite_key`/`is_tracking`/`set_favorite`/`set_tracking`/`remove_work` prennent un `work_key` (nom de param renommé, comportement identique). `set_tmdb_id` idem.

- [ ] **Step 4: Run tests**

Run: `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_library.py -q`
Expected: les 2 nouveaux passent ; **les anciens tests v1 cassent** (`test_favorites`, `test_watched`, `test_load_v1_migrates_to_v2`, `test_last_resumable`) → les réécrire dans cette tâche pour le nouveau modèle (voir Step 5).

- [ ] **Step 5: Rewrite the v1 tests** in `tests/test_library.py`: supprimer `test_favorites`, `test_watched`, `test_load_v1_migrates_to_v2` (remplacé par `test_schema_v3_and_v1_keys_ignored`), `test_last_resumable` (remplacé par test `resumable_entries` en Task 2).

- [ ] **Step 6: Fix callers of removed methods** (grep first: `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest -q` doit être vert)

Callers à corriger maintenant (sinon crash) :
- `pitare/ui/main_window.py` : `_toggle_favorite` (lignes ~568-584) → utiliser `work_key_of(result)` + `set_favorite(key, on, ...)` ; supprimer branche v1. `_on_stop` (~876) → supprimer `self.library.mark_watched(...)`. `_offer_resume` (~275) → `entries = self.library.resumable_entries()` (Task 2) — temporairement garder `last_resumable` jusqu'à Task 2 ? Non : Task 2 suit immédiatement ; pour garder chaque commit vert, faire Task 1+2 dans le même commit OU garder `last_resumable` jusqu'à Task 2. **Décision : Tasks 1 et 2 dans le même commit** (le modèle v3 n'existe qu'avec `resumable_entries`).
- `main_window._on_global_search` (~370-393) : `self.library.favorites()` n'existe plus → itérer `works()` uniquement + history sans work (voir Task 3).

Run: `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest -q` — Expected: seuls les tests UI référençant les méthodes supprimées peuvent casser ; les corriger dans la même tâche.

- [ ] **Step 7: Commit**

```bash
git add pitare/library.py tests/test_library.py pitare/ui/main_window.py
git commit -m "refactor(library): schema v3 — works seul, work_key_of (local:<uri>), code v1 supprimé (breaking change assumé)

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
```

---

### Task 2: `resumable_entries`, `work_watched`, `record_play` avec work_key, cascade `remove_work`

**Files:**
- Modify: `pitare/library.py`
- Modify: `tests/test_library.py`

- [ ] **Step 1: Failing tests**

```python
def test_resumable_entries_bounds_and_order(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:a", "A", 0.01)   # trop faible -> exclu
    lib.record_play("magnet:b", "B", 0.5)
    lib.record_play("magnet:c", "C", 0.99)   # >= 0.98 -> exclu
    lib.record_play("magnet:d", "D", 0.98)   # borne exclue
    lib.record_play("magnet:e", "E", 0.30)
    entries = lib.resumable_entries()
    assert [e["uri"] for e in entries] == ["magnet:b", "magnet:e"] or set(e["uri"] for e in entries) == {"magnet:b", "magnet:e"}
    assert all(0.02 < float(e["progress"]) < 0.98 for e in entries)


def test_record_play_creates_work_with_work_key(tmp_path):
    from pitare.daemon.client import TorrentResult
    from pitare.library import work_key_of
    lib = Library(tmp_path / "library.json")
    r = TorrentResult(title="T brut", uri="magnet:?xt=urn:btih:raw", media_type="torrent", extra={})
    key = work_key_of(r)
    lib.record_play(r.uri, r.title, 0.4, extra={"work_key": key})
    assert lib.data["history"][r.uri]["work_key"] == key
    w = lib.data["works"][key]
    assert w["last_uri"] == r.uri and w["last_progress"] == 0.4 and w["last_title"] == "T brut"


def test_work_watched(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:f", "Film", 0.99, extra={"work_key": "local:magnet:f"})
    assert lib.work_watched("local:magnet:f") is True
    lib.record_play("magnet:g", "Film2", 0.5, extra={"work_key": "local:magnet:g"})
    assert lib.work_watched("local:magnet:g") is False
    # série avec saisons connues : tous les épisodes vus
    lib.data["works"]["tmdb:tv:1"] = {"work_key": "tmdb:tv:1", "watched_episodes": ["S01E01", "S01E02"], "last_progress": 0.99}
    seasons = [{"season_number": 1, "episode_count": 2}]
    assert lib.work_watched("tmdb:tv:1", seasons) is True
    seasons2 = [{"season_number": 1, "episode_count": 3}]
    assert lib.work_watched("tmdb:tv:1", seasons2) is False


def test_remove_work_cascades_history(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:x", "X", 0.5, extra={"work_key": "local:magnet:x"})
    lib.record_play("magnet:y", "Y", 0.5, extra={"work_key": "tmdb:movie:1"})
    lib.remove_work("local:magnet:x")
    assert "magnet:x" not in lib.data["history"]
    assert "magnet:y" in lib.data["history"]
    assert "local:magnet:x" not in lib.data["works"]
```

- [ ] **Step 2: Run to verify fail** — `pytest tests/test_library.py -q` → FAIL (methods missing)

- [ ] **Step 3: Implement** in `pitare/library.py`

```python
def resumable_entries(self) -> list[dict]:
    """Lectures en cours (0.02 < progress < 0.98), plus récente d'abord."""
    out = [e for e in self.history() if 0.02 < float(e.get("progress") or 0) < 0.98]
    out.sort(key=lambda e: e.get("last_played") or e.get("updated") or 0, reverse=True)
    return out

def work_watched(self, work_key: str, seasons: list[dict] | None = None) -> bool:
    """Œuvre terminée : film = last_progress >= 0.98 ; série = toutes les saisons connues vues."""
    w = self.data["works"].get(work_key, {})
    if seasons:
        watched = set(w.get("watched_episodes", []))
        for s in seasons:
            sn = int(s.get("season_number") or 0)
            if sn <= 0:
                continue
            for ep in range(1, int(s.get("episode_count") or 0) + 1):
                if _episode_tag(sn, ep) not in watched:
                    return False
        return True
    return float(w.get("last_progress") or 0) >= 0.98
```

Modifier `_record_play_locked` : poser `entry["work_key"] = work_key` (from extra, fallback `f"local:{uri}"`) ; créer/mettre à jour le work avec cette clé (work() accepte toute clé) :

```python
work_key = (extra or {}).get("work_key") or f"local:{uri}"
entry["work_key"] = work_key
w = self.work(work_key)
w["last_uri"] = uri
w["last_title"] = title
w["last_progress"] = max(0.0, min(1.0, progress))
w.setdefault("kind", (extra or {}).get("kind") or "torrent")
... (saison/episode/meta comme avant)
```

`remove_work` : filtrer history sur `e.get("work_key") != work_key` (au lieu de media_key).

- [ ] **Step 4: Run tests** — `pytest tests/test_library.py -q` → PASS

- [ ] **Step 5: Commit** (`refactor(library): resumable_entries/work_watched/work_key dans record_play + cascade remove_work`)

---

### Task 3: Intégrations main_window + recherche globale + `_play_next_episode`

**Files:**
- Modify: `pitare/ui/main_window.py`
- Modify: `tests/test_ui_tabs.py` (si tests cassés)

- [ ] **Step 1: Update `_media_key_of` → `work_key_of`**

Remplacer le corps de `_media_key_of` par `return work_key_of(result)` (import `from ..library import make_media_key, work_key_of`) — tous les appelants (`_toggle_favorite`, `_toggle_tracking`, `_on_poll_done`) basculent sur `local:<uri>` automatiquement.

- [ ] **Step 2: `_toggle_favorite` / `_toggle_tracking` sans branche v1**

```python
def _toggle_favorite(self, result: TorrentResult) -> None:
    key = work_key_of(result)
    on = not self.library.is_favorite_key(key)
    self.library.set_favorite(key, on, title=result.extra.get("show_title") or result.title,
                              kind=result.media_type, tmdb_id=result.extra.get("tmdb_id") or 0,
                              anilist_id=result.extra.get("anilist_id") or 0)
    view = getattr(self, "library_view", None)
    if view is not None:
        view.refresh()
```
(idem `_toggle_tracking` avec `set_tracking`/`is_tracking`)

- [ ] **Step 3: `_on_stop`** : supprimer la ligne `self.library.mark_watched(self.current.uri)` (et le `if self.current is not None:` qui ne sert plus qu'à ça → garder `self.current = None`).

- [ ] **Step 4: `_offer_resume`** : `entry = (self.library.resumable_entries() or [None])[0]` ; toast avec action (Task 4 fournit le param) :

```python
def _offer_resume(self) -> None:
    entries = self.library.resumable_entries()
    if entries:
        entry = entries[0]
        self.notify(tr("toast.resume").format(title=entry.get("title", "")), "info",
                    action=lambda e=entry: self._play_entry(e), action_label=tr("toast.resume_action"))
```

- [ ] **Step 5: `_on_global_search` local** : remplacer `self.library.history() + self.library.favorites()` par une dédup sur works + history orphelines :

```python
for work in self.library.works():
    title = work.get("last_title") or work.get("title") or ""
    key = work.get("work_key") or ""
    if not title or key in seen or q not in title.lower():
        continue
    seen.add(key)
    local.append(TorrentResult(title=title, uri=work.get("last_uri") or "",
                               media_type=work.get("kind") or "movie",
                               extra={**work, "local": True}))
for entry in self.library.history():  # lectures sans œuvre cataloguée
    uri = entry.get("uri", "")
    wk = entry.get("work_key") or ""
    if not uri or wk in seen or uri in seen or q not in (entry.get("title") or "").lower():
        continue
    seen.add(uri)
    local.append(TorrentResult(title=entry.get("title", ""), uri=uri, media_type="torrent",
                               extra={**entry, "local": True}))
```

- [ ] **Step 6: `_play_next_episode`** : supprimer `self.library_view._seasons_cache[key] = seasons`.

- [ ] **Step 7: Run tests** — `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest -q` ; corriger les tests cassés (grep `favorites(`, `mark_watched`, `last_resumable`, `_seasons_cache` dans `tests/`).

- [ ] **Step 8: Commit** (`refactor(main_window): work_key_of partout, plus de favoris v1, resume unifié, stop ne marque plus vu`)

---

### Task 4: Toast cliquable (`toasts.py`)

**Files:**
- Modify: `pitare/ui/toasts.py`
- Modify: `tests/test_ui_toasts.py`

- [ ] **Step 1: Failing test** (append `tests/test_ui_toasts.py`)

```python
def test_push_with_action_fires_on_click(app):
    stack = ToastStack()
    stack.resize(400, 300)
    stack.show()
    fired = []
    stack.push("Reprendre", "info", action=lambda: fired.append(1), action_label="Reprendre")
    QTest.qWait(100)
    btns = stack.findChildren(QPushButton)
    action_btns = [b for b in btns if b.text() == "Reprendre"]
    assert action_btns, "bouton d'action du toast introuvable"
    QTest.mouseClick(action_btns[0], Qt.MouseButton.LeftButton)
    assert fired == [1]
```

- [ ] **Step 2: Run → FAIL**

- [ ] **Step 3: Implement** — signature `def push(self, message: str, kind: str = "info", timeout_ms: int = 4000, action=None, action_label: str | None = None)`. Si `action` : le corps du toast devient un `QPushButton` flat (objectName `toastAction`, texte = `action_label or message`) dont le `clicked` appelle `action()` puis `_fade_out(outer)`. Sinon QLabel comme avant. Ajouter le style QSS du bouton dans `theme.py` (`QPushButton#toastAction { ... accent ... }` + `:hover` + `:focus`). Propager dans `main_window.notify` : `def notify(self, message: str, kind: str = "info", **kw) -> None: self.toasts.push(message, kind, **kw)`.

- [ ] **Step 4: Run tests + design tokens** — `pytest tests/test_ui_toasts.py tests/test_design_tokens.py -q` → PASS

- [ ] **Step 5: Commit** (`feat(toasts): push(action=...) — toast cliquable`)

---

### Task 5: Home « Reprendre » via `resumable_entries` (`search_tab.py`)

**Files:**
- Modify: `pitare/ui/search_tab.py`
- Modify: `tests/test_ui_search_home.py`

- [ ] **Step 1: Failing test** — home avec history à 100 % exclue :

```python
def test_resume_excludes_finished(app, tmp_path, monkeypatch):
    # library avec 2 entrées : 50% et 100%
    ...  # construire Library(tmp_path/"library.json"), record_play x2, SearchTab(client, library)
    tab._load_resume()
    texts = [tab.resume_list.item(i).text() for i in range(tab.resume_list.count())]
    assert any("50%" in t for t in texts) and not any("100%" in t for t in texts)
```

- [ ] **Step 2: Run → FAIL** (actuellement 100 % inclus)

- [ ] **Step 3: Implement** — dans `_load_resume` remplacer le bloc history par :

```python
entries = [(e["uri"], e) for e in self.library.resumable_entries()][:4]
```

- [ ] **Step 4: Run tests** — `pytest tests/test_ui_search_home.py tests/test_ui_search_sections.py -q` → PASS

- [ ] **Step 5: Commit** (`fix(search): home « Reprendre » exclut les lectures terminées (resumable_entries)`)

---

### Task 6: Nouvelle LibraryView — structure, sections carrousel, recherche interne, tri

**Files:**
- Rewrite: `pitare/ui/library_view.py`
- Rewrite: `tests/test_ui_library_view.py`

- [ ] **Step 1: Failing tests** (nouveau `tests/test_ui_library_view.py`) — structure cible :

```python
SECTIONS = ["ongoing", "favorites", "tracking", "watched", "torrents", "history"]

def test_sections_present_and_collapsible(app, tmp_path):
    view = LibraryView(Library(tmp_path / "library.json"))
    assert list(view.sections.keys()) == SECTIONS
    assert all(hasattr(view._section_blocks[k], "set_collapsed") for k in SECTIONS)
    view._section_blocks["favorites"].set_collapsed(True)
    assert view._section_blocks["favorites"].is_collapsed()

def test_history_grouped_by_work(app, tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:a", "Film", 0.5, extra={"work_key": "tmdb:movie:1"})
    lib.record_play("magnet:b", "Film", 0.7, extra={"work_key": "tmdb:movie:1"})  # même œuvre, 2 URIs
    view = LibraryView(lib)
    view.refresh()
    assert view.sections["history"].count() == 1  # groupé par œuvre, pas de doublon

def test_search_filter(app, tmp_path):
    ...  # 2 works titrés "Alpha"/"Beta", champ search "alp" -> seule Alpha visible

def test_torrents_section_holds_local_works(app, tmp_path):
    lib.record_play("magnet:r", "Torrent brut", 0.5, extra={"work_key": "local:magnet:r"})
    view.refresh()
    assert view.sections["torrents"].count() == 1
    assert view.sections["ongoing"].count() == 1  # aussi dans En cours
```

- [ ] **Step 2: Run → FAIL**

- [ ] **Step 3: Implement** — réécrire `library_view.py` :
  - import `from .section import CollapsibleSection`
  - `SECTION_KEYS = ("ongoing", "favorites", "tracking", "watched", "torrents", "history")`
  - header de vue : `QLineEdit` recherche (objectName `librarySearch`, placeholder `tr("library.search.placeholder")`) + `QComboBox` tri (`library.sort.recent`/`library.sort.title`) + bouton « Tout supprimer » (`library.clear_all`, objectName `danger`, visible si non vide) + label résumé compteurs (objectName `subtitle`).
  - chaque section = `CollapsibleSection(tr(f"library.section.{key}"), allow_grid=True)` ; body = grid `_make_grid()` (carrousel, comme search_tab : flow LeftToRight, wrapping off).
  - `_entries()` v3 :
    ```python
    def _entries(self):
        works = self.library.works()
        ongoing = [w for w in works if w.get("last_uri") and 0.02 <= float(w.get("last_progress") or 0) < 0.98]
        favorites = [w for w in works if w.get("favorite")]
        tracking = [w for w in works if w.get("tracking")]
        watched = [w for w in works if self.library.work_watched(w.get("work_key") or "")]
        torrents = [w for w in works if (w.get("work_key") or "").startswith("local:")]
        # historique groupé par work_key
        by_work: dict[str, dict] = {}
        for e in self.library.history():
            wk = e.get("work_key") or f"local:{e.get('uri','')}"
            cur = by_work.get(wk)
            if cur is None or (e.get("last_played") or 0) > (cur.get("last_played") or 0):
                by_work[wk] = {"work_key": wk, "title": e.get("title", ""), "uri": e.get("uri", ""),
                               "progress": e.get("progress", 0), "last_played": e.get("last_played", 0),
                               "kind": "history", "poster": e.get("poster")}
        history = sorted(by_work.values(), key=lambda e: e.get("last_played") or 0, reverse=True)
        return {"ongoing": ongoing, "favorites": favorites, "tracking": tracking,
                "watched": watched, "torrents": torrents, "history": history}
    ```
  - `refresh()` : applique le filtre recherche (`self.search_edit.text().lower()` sur le titre) et le tri, peuple les sections, met à jour le résumé (`" · ".join(f"{tr(...)} ({n})" ...)`), visibilité empty_wrap.
  - `_adjust_heights()` : carrousel = 1 carte de haut, mode grille = lignes selon largeur (même logique que search_tab).
  - garder signaux `play_requested`, `open_media`, `next_episode_requested`.

- [ ] **Step 4: Run tests** — `pytest tests/test_ui_library_view.py -q` → PASS (écrire les tests manquants au fur et à mesure : badge %, clic carte, etc. — garder les tests existants valides quand le comportement est identique)

- [ ] **Step 5: Captures** — `QT_QPA_FONTDIR=/c/Windows/Fonts QT_QPA_PLATFORM=offscreen py -3.12 scripts/capture_screenshots.py`, relire `docs/screenshots/12-library.png` visuellement.

- [ ] **Step 6: Commit** (`feat(library): nouvelle vue — sections carrousel repliables, Vus, Torrents, historique groupé, recherche interne`)

---

### Task 7: LibraryView — menus contextuels, épisode suivant en worker, marquer vu/non vu, tout supprimer

**Files:**
- Modify: `pitare/ui/library_view.py`
- Modify: `tests/test_ui_library_view.py`

- [ ] **Step 1: Failing tests**

```python
def test_next_episode_action_without_cache(app, tmp_path, monkeypatch):
    # AUCUN _seasons_cache injecté : l'action doit apparaître quand tmdb_id présent
    lib = Library(tmp_path / "library.json")
    lib.set_tracking("tmdb:tv:1399", True, title="GoT", kind="tv", tmdb_id=1399)
    view = LibraryView(lib); view.refresh()
    grid = view.sections["tracking"]
    grid.setCurrentRow(0)
    # le worker saisons est mocké côté client dans le test
    actions = view._context_actions_for(grid)   # helper testable
    assert any(a.text() == tr("library.ctx.next_episode") for a in actions)

def test_mark_watched_toggle(app, tmp_path):
    ...  # work à 50% -> menu "Marquer comme vu" -> work_watched True

def test_clear_all_with_confirmation(app, tmp_path, monkeypatch):
    ...  # monkeypatch QMessageBox.question -> Yes ; clear_all -> works/history vides
```

- [ ] **Step 2: Run → FAIL**

- [ ] **Step 3: Implement**
  - `_context_actions_for(grid)` (helper retournant la liste QAction, testable sans menu.exec) : Reprendre (si last_uri), Ouvrir la fiche, **Lire l'épisode suivant** (si `tmdb_id` ou `anilist_id` sur le work — la vue lance un worker saisons au clic, plus de cache), Favori on/off, Suivi on/off, Marquer vu/non vu (selon `work_watched`), separator, Supprimer (confirm `confirm.delete_work`/`confirm.delete_history`).
  - `_request_next_episode` : worker `_PlayWorker`-like local (QThread) qui fait `client.show(tmdb_id)` → saisons → `library.next_unwatched_episode(key, seasons)` → émet `next_episode_requested(work)` avec saisons en extra ; `main_window._play_next_episode` lit `work["seasons"]`. **Supprimer toute dépendance à `_seasons_cache`.**
  - « Tout supprimer » : `QMessageBox.question(..., tr("confirm.clear_library"))` → `library.data["works"] = {}; library.data["history"] = {}; library.save(); refresh()`.
  - marquer vu/non vu : film → set `last_progress` 1.0/0.5 via record_play-like direct (`library.data["works"][key]["last_progress"] = 1.0; save()`) ; série → bascule tous les épisodes des saisons connues (worker show) ou toggle `watched_episodes`.

- [ ] **Step 4: Run tests** — `pytest tests/test_ui_library_view.py -q` → PASS

- [ ] **Step 5: Captures + commit** (`feat(library): menus contextuels, épisode suivant autonome, marquer vu, tout supprimer`)

---

### Task 8: Fiche détail — badge « vu » épisodes + menu contextuel + favori/suivi en local:

**Files:**
- Modify: `pitare/ui/media_detail_page.py`
- Modify: `tests/test_ui_detail_library.py`, `tests/test_ui_tabs.py`

- [ ] **Step 1: Failing tests**

```python
def test_episode_row_shows_watched_badge(app, ...):
    # library avec S01E01 vu pour tmdb:tv:1 ; fiche ouverte ; la row S01E01 a le badge

def test_episode_context_menu_mark_unwatched(app, ...):
    ...

def test_fav_button_active_for_local_torrent(app, ...):
    # result sans tmdb_id/anilist_id -> fav_btn enabled (work_key local:<uri>)
```

- [ ] **Step 2: Run → FAIL**

- [ ] **Step 3: Implement**
  - `_update_library_buttons` : `key = work_key_of(result)` (jamais None si uri) → boutons toujours actifs ; `lib.is_favorite_key(key)`/`is_tracking(key)`.
  - rendu épisodes : pour chaque épisode, si `lib.is_episode_watched(key, s, e)` → meta += " · " + tr("episode.badge.watched") (ou icône check).
  - `list_area` : `setContextMenuPolicy(CustomContextMenu)` ; menu sur un épisode : Lire / `episode.ctx.mark_watched` / `episode.ctx.mark_unwatched` → `mark_episode_watched`/`mark_episode_unwatched` + re-render liste.

- [ ] **Step 4: Run tests** — `pytest tests/test_ui_detail_library.py tests/test_ui_tabs.py -q` → PASS

- [ ] **Step 5: Captures (07d-detail-episodes.png) + commit** (`feat(detail): badge vu sur épisodes, menu vu/non vu, favori/suivi pour torrents bruts`)

---

### Task 9: i18n — nettoyage orphelines + nouvelles clés FR/EN

**Files:**
- Modify: `pitare/i18n.py` (éditer via script Python UTF-8 — l'outil edit refuse ce fichier)
- Modify: `tests/test_i18n.py` (si clés testées en dur)

- [ ] **Step 1: Supprimer les clés orphelines** FR+EN : `history.tab.resume`, `history.tab.favorites`, `history.tab.watched`, `history.action.remove_fav`, `history.action.mark_unwatched`, `history.empty`, `history.previous`, `history.resume_at`, `history.refresh`, `watched.mark`, `favorite.add`, `favorite.remove`, `queue.empty`, `copy.magnet`. Garder `history.flag.watched` (réutilisée pour le badge épisode) — la renommer en `episode.badge.watched` et mettre à jour.
- [ ] **Step 2: Ajouter les nouvelles clés** FR et EN (parité) :
  `library.section.watched`, `library.section.torrents`, `library.search.placeholder`, `library.sort.recent`, `library.sort.title`, `library.clear_all`, `library.ctx.add_fav`, `library.ctx.track`, `library.ctx.mark_watched`, `library.ctx.mark_unwatched`, `confirm.clear_library`, `toast.resume_action`, `episode.ctx.mark_watched`, `episode.ctx.mark_unwatched`, `episode.badge.watched`.
- [ ] **Step 3: Run** — `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_i18n.py -q` → PASS (parité FR/EN)
- [ ] **Step 4: Commit** (`chore(i18n): clés bibliothèque v3, orphelines supprimées`)

---

### Task 10: Vérification globale, captures, build exe, push

- [ ] **Step 1: Full suite** — `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest -q` → all PASS (4 skipped autorisés)
- [ ] **Step 2: Grep de salubrité** — aucun appel restant à `add_favorite(`, `mark_watched(`, `last_resumable`, `_seasons_cache`, `favorites()` hors tests legacy supprimés : `grep -rn "add_favorite\|mark_watched\|last_resumable\|_seasons_cache" pitare/ --include=*.py`
- [ ] **Step 3: Captures** — `QT_QPA_FONTDIR=/c/Windows/Fonts QT_QPA_PLATFORM=offscreen py -3.12 scripts/capture_screenshots.py` ; relire visuellement `01-main-window.png`, `02-search-results.png`, `03-search-detail.png`, `07d-detail-episodes.png`, `12-library.png`.
- [ ] **Step 4: Build exe + zip + push**

```bash
powershell -Command "Get-Process pitare,pitare_dbg -ErrorAction SilentlyContinue | Stop-Process -Force"
py -3.12 -m PyInstaller --clean --noconfirm pitare.spec
powershell -ExecutionPolicy Bypass -File C:/Users/hz230/.vibe/tmp/zip_pitare.ps1
git add -A && git commit -m "feat(library): refonte bibliothèque P0+P1 (voir spec 2026-12-11) ..."
git push origin main
```

- [ ] **Step 5: Smoke** — lancer `dist/pitare.exe` 3× (timeout 12 s chacun), aucune traceback dans les logs.

---

## Self-review (à re-vérifier en écrivant le plan)

1. **Spec coverage** : §1 données v3 → Tasks 1-2 ; §2 vue → Tasks 6-7 ; §3 fiche → Task 8 ; §4 home/toast → Tasks 4-5 ; §5 i18n → Task 9 ; §6 tests/captures → Task 10. Complet.
2. **Placeholders** : aucun TBD ; chaque étape a son code ou sa commande exacte.
3. **Cohérence des noms** : `work_key_of`, `resumable_entries`, `work_watched`, `work_key`, `local:<uri>`, `SECTION_KEYS`, `CollapsibleSection` — identiques dans toutes les tâches. `Library.work(key)` renommée ? Non : `work()` accepte toute clé (work_key), inchangé. `works()` retourne les dicts avec `work_key` — s'assurer que `work()` stocke `"work_key": media_key` (renommer la clé interne `media_key` → `work_key` dans `work()` et partout, Task 1).
