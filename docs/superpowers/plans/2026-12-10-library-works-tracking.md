# Bibliothèque — favoris, suivi, reprise et épisode suivant au niveau œuvre

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transformer la librairie locale (actuellement indexée par URI de torrent) en une vraie bibliothèque au niveau œuvre (film / série / anime via TMDB + AniList) : favoris et suivi par œuvre, « En cours » avec reprise précise et bouton « Épisode suivant », historique, le tout dans une page dédiée à cartes.

**Architecture:** `pitare/library.py` gagne un schéma v2 : un dict `works` indexé par `media_key` (`tmdb:movie:<id>`, `tmdb:tv:<id>`, `anilist:<id>`) stockant titre, poster, favori, suivi, épisodes vus (`"SxxEyy"`) et dernière lecture ; `history` reste par URI de torrent mais chaque entrée porte désormais `media_key`/`season`/`episode` quand disponible (déjà dans `TorrentResult.extra`). Une nouvelle vue `pitare/ui/library_view.py` remplace `history_view.py` dans la sidebar (renommée « Bibliothèque ») avec 4 sections à cartes : En cours, Favoris, Suivi, Historique. Le marquage « vu » à 98% devient un marquage par épisode pour les séries. Migration transparente de l'ancien `library.json`.

**Tech Stack:** PySide6 (Qt), JSON local (`~/.config/pitare/library.json`), TMDB via `ElementumClient` (`client.show(tmdb_id)` pour les saisons), AniList GraphQL (`pitare/anime.py`), i18n FR/EN dans `pitare/i18n.py`, tests `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py`.

---

## Schéma de données (contrat utilisé par toutes les tâches)

```json
{
  "version": 2,
  "history": { "<uri>": {"title": "...", "progress": 0.42, "duration": 5400, "updated": 1234, "media_key": "tmdb:tv:1399", "season": 1, "episode": 3} },
  "works": {
    "tmdb:tv:1399": {
      "media_key": "tmdb:tv:1399", "kind": "tv", "tmdb_id": 1399, "anilist_id": 0,
      "title": "Game of Thrones", "poster": "https://image.tmdb.org/...", "overview": "...",
      "favorite": true, "tracking": true, "added": 1234,
      "watched_episodes": ["S01E01", "S01E02"],
      "last_uri": "magnet:...", "last_title": "...S01E03...", "last_progress": 0.0, "last_season": 1, "last_episode": 3, "last_updated": 1234
    }
  },
  "favorites": [], "watched": []
}
```

- `media_key` : `make_media_key(media_type, tmdb_id, anilist_id)` → `"tmdb:movie:<id>"` / `"tmdb:tv:<id>"` / `"anilist:<id>"` (anime sans TMDB). `"episode"` → `tv`, `"movie"` → `movie`, sinon `anilist` si `anilist_id` sinon `tmdb` si `tmdb_id` sinon None (pas d'œuvre → reste purement dans `history`).
- Les anciennes clés `favorites` / `watched` (listes d'URIs) sont conservées en lecture seule pour migration, plus utilisées en écriture.

---

### Task 1: `library.py` — schéma v2, `media_key`, migration

**Files:**
- Modify: `pitare/library.py`
- Test: `tests/test_library.py`

- [ ] **Step 1: Write the failing tests** — append to `tests/test_library.py`:

```python
def test_make_media_key():
    assert make_media_key("movie", 550, 0) == "tmdb:movie:550"
    assert make_media_key("tv", 1399, 0) == "tmdb:tv:1399"
    assert make_media_key("episode", 1399, 0) == "tmdb:tv:1399"
    assert make_media_key("anime", 0, 21) == "anilist:21"
    assert make_media_key("torrent", 0, 0) is None

def test_load_v1_migrates_to_v2(tmp_path):
    p = tmp_path / "library.json"
    p.write_text(json.dumps({"history": {"magnet:x": {"title": "Old", "progress": 0.5, "updated": 1}},
                             "favorites": [{"uri": "magnet:x", "title": "Old", "added": 1}],
                             "watched": ["magnet:x"]}), encoding="utf-8")
    lib = Library(p)
    assert lib.data["version"] == 2
    assert "works" in lib.data
    assert lib.data["history"]["magnet:x"]["title"] == "Old"  # historique conservé
    assert lib.is_favorite("magnet:x")  # migration favori URI -> conservé lisible

def test_work_favorite_tracking_roundtrip(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.set_favorite("tmdb:tv:1399", True, title="GoT")
    lib.set_tracking("tmdb:tv:1399", True)
    lib2 = Library(tmp_path / "library.json")
    w = lib2.work("tmdb:tv:1399")
    assert w["favorite"] is True and w["tracking"] is True and w["title"] == "GoT"

def test_episode_watched_marks(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.mark_episode_watched("tmdb:tv:1399", 1, 3)
    lib.mark_episode_watched("tmdb:tv:1399", 1, 3)  # idempotent
    assert lib.work("tmdb:tv:1399")["watched_episodes"] == ["S01E03"]
    lib.mark_episode_unwatched("tmdb:tv:1399", 1, 3)
    assert lib.work("tmdb:tv:1399")["watched_episodes"] == []
```

- [ ] **Step 2: Run to verify they fail**

  `py -3.12 -m pytest tests/test_library.py -q 2>&1 | tr '\r' '\n' | tail -3` → FAIL (`make_media_key` import error)

- [ ] **Step 3: Implement** in `pitare/library.py` (keep existing methods working; `favorites()`/`is_favorite(uri)` keep reading legacy list for backward compat with `main_window._on_global_search` until Task 8):

```python
def make_media_key(media_type: str, tmdb_id: int, anilist_id: int = 0) -> str | None:
    if media_type == "episode":
        media_type = "tv"
    if anilist_id and media_type not in ("movie", "tv"):
        return f"anilist:{anilist_id}"
    if tmdb_id and media_type in ("movie", "tv"):
        return f"tmdb:{media_type}:{tmdb_id}"
    if anilist_id:
        return f"anilist:{anilist_id}"
    return None
```

  - `__init__`: `self.data = {"version": 2, "history": {}, "works": {}, "favorites": [], "watched": []}`; `load()` merges old keys, sets `version`.
  - `work(key) -> dict` (crée l'entrée vide si absente, sans sauvegarder), `works() -> list[dict]` triée par `added`/`last_updated` desc.
  - `set_favorite(key, on, title="", poster="", kind="", tmdb_id=0, anilist_id=0)`, `is_favorite_key(key)`, `set_tracking(key, on, **meta)`, `is_tracking(key)`.
  - `mark_episode_watched(key, season, episode)` / `mark_episode_unwatched` / `is_episode_watched(key, s, e)` avec `"S%02dE%02d" % (s, e)`.
  - `record_play(uri, title, progress, extra)` : si `extra` contient `media_key`, met à jour le work (`last_uri`, `last_progress`, `last_season`, `last_episode`, `last_updated`, et `title`/`poster` si fournis).

- [ ] **Step 4: Run tests** — `py -3.12 -m pytest tests/test_library.py -q 2>&1 | tr '\r' '\n' | tail -1` → all pass.
- [ ] **Step 5: Commit** — `git commit -m "feat(library): schéma v2, media_key, favoris/suivi par œuvre, épisodes vus"`

---

### Task 2: `record_play` branche les métadonnées œuvre depuis la lecture

**Files:**
- Modify: `pitare/ui/main_window.py` (`_poll_status` ~L598, `_start_play_worker` ~L490)
- Test: `tests/test_library.py` (niveau donnée) — test que `record_play` avec `extra={"media_key": "tmdb:tv:1399", "season": 1, "episode": 3}` met à jour le work.

- [ ] **Step 1-2:** test + run failing.
- [ ] **Step 3:** dans `_start_play_worker`, extraire `media_key = make_media_key(kind, tmdb_id, result.extra.get("anilist_id") or 0)` et passer `extra={"media_key": media_key, "season": season, "episode": episode, "tmdb_id": tmdb_id, "anilist_id": ...}` ; dans `_poll_status`, appeler `self.library.record_play(self.current.uri, self.current.title, ratio, extra={"media_key": ..., "season": ..., "episode": ..., "duration": dur})`.
- [ ] **Step 4:** tests pass. **Step 5:** commit `feat(library): record_play relie l'historique aux œuvres (media_key/saison/épisode)`.

---

### Task 3: Vue `library_view.py` — squelette page à 4 sections

**Files:**
- Create: `pitare/ui/library_view.py`
- Modify: `pitare/ui/main_window.py` (remplace `HistoryView` par `LibraryView` dans le stack, index 5), `pitare/ui/sidebar.py` (`nav.history` → `nav.library` « Bibliothèque »), `pitare/i18n.py` (clés FR/EN, parité testée par `tests/test_i18n.py`)
- Test: `tests/test_ui_library_view.py` (QApplication nommée, `QT_QPA_PLATFORM=offscreen` dans le fixture uniquement)

- [ ] **Step 1:** test: `LibraryView(Library(tmp_path/"library.json"))` expose `sections == ["ongoing", "favorites", "tracking", "history"]`, émet `play_requested(object)` et `open_media(object)`.
- [ ] **Step 2:** failing run.
- [ ] **Step 3:** `LibraryView(QWidget)` avec `QScrollArea` contenant un `QVBoxLayout` de 4 `QGroupBox`-like sections (label de section + `QGridLayout` de cartes via `QFlowLayout`-simple ou grille fixe 6 colonnes, `NoDragDrop`), état vide (`empty_state.py`) si aucune entrée. Cartes = réutilisation du pattern carte de `catalogue.py` (poster via `thumbnails.py`, titre, sous-titre) + barre de progression pour « En cours ». Signaux `play_requested(TorrentResult)` (reprise) et `open_media(dict)` (ouvrir la fiche).
- [ ] **Step 4:** `py -3.12 -m pytest tests/test_ui_library_view.py -q` pass. **Step 5:** commit `feat(ui): page Bibliothèque à 4 sections (En cours/Favoris/Suivi/Historique)`.

---

### Task 4: Section « En cours » — reprise + progression

**Files:**
- Modify: `pitare/ui/library_view.py`, `pitare/i18n.py`
- Test: `tests/test_ui_library_view.py`

- [ ] Steps 1-2: test — étant donné un work `tmdb:tv:1399` avec `last_progress=0.42, last_uri="magnet:x"`, la section « En cours » contient une carte avec barre à 42% et un bouton « Reprendre » qui émet `play_requested` avec un `TorrentResult(uri="magnet:x", ...)`.
- [ ] **Step 3:** `_ongoing()` = works ayant `last_uri` et `last_progress < 1`, triés par `last_updated` desc ; carte avec `QProgressBar` + bouton `tr("library.resume")`.
- [ ] **Step 4-5:** tests + commit `feat(library): section En cours avec reprise à la position exacte`.

---

### Task 5: Bouton « Épisode suivant » pour les séries suivies/en cours

**Files:**
- Modify: `pitare/ui/library_view.py`, `pitare/ui/main_window.py` (handler `_play_next_episode(media_key)`)
- Test: `tests/test_ui_library_view.py` + `tests/test_library.py` (`next_unwatched_episode`)

- [ ] Steps 1-2: test — work `tmdb:tv:1399` avec `watched_episodes=["S01E01","S01E02"]` et saisons TMDB mockées `[{season_number:1, episode_count:10}]` → `next_unwatched_episode` retourne `(1, 3)`.
- [ ] **Step 3:** `Library.next_unwatched_episode(key, seasons)` (logique pure, testable sans Qt) : premier `(s, e)` non dans `watched_episodes` en parcourant les saisons ; `None` si tout vu. Dans la vue, bouton `tr("library.next_episode")` sur les cartes de séries ; clic → `main_window` lance `client.streams(tmdb_id, "episode", s, e, title=...)` puis `_play(streams[0])` (même pattern que `_try_auto_next_episode`).
- [ ] **Step 4-5:** tests + commit `feat(library): calcul et lecture de l'épisode suivant non vu`.

---

### Task 6: Favoris + Suivi + bouton favori sur la fiche détail

**Files:**
- Modify: `pitare/ui/library_view.py` (sections Favoris/Suivi), `pitare/ui/media_detail_page.py` (bouton favori/suivi dans le header, résout le point M1 de l'audit), `pitare/ui/main_window.py` (`_toggle_favorite` devient œuvre-level via `media_key`), `pitare/i18n.py`
- Test: `tests/test_ui_library_view.py`, `tests/test_ui_tabs.py`

- [ ] Steps 1-2: test — `set_favorite("tmdb:movie:550", True)` → carte dans la section Favoris ; clic bouton favori sur `MediaDetailPage` toggle `library.is_favorite_key`.
- [ ] **Step 3:** sections Favoris (works `favorite=true`) et Suivi (`tracking=true`) ; sur la fiche détail, deux `QPushButton` (cœur / signet) dont l'état reflète la librairie, clic → `main_window._toggle_favorite(result)` / `_toggle_tracking(result)` qui construisent le `media_key` depuis `result.extra` et mettent à jour la librairie + rafraîchissent la vue.
- [ ] **Step 4-5:** tests + commit `feat(library): favoris et suivi par œuvre, boutons sur la fiche détail`.

---

### Task 7: Marquage « vu » automatique à 98% au niveau épisode

**Files:**
- Modify: `pitare/ui/main_window.py` (`_poll_status` ~L585-600, `_on_stop` ~L666)
- Test: `tests/test_library.py`

- [ ] Steps 1-2: test — `record_play` à `progress=0.99` sur une entrée avec `media_key`/`season`/`episode` marque l'épisode vu dans le work (et `mark_watched` legacy sur l'URI reste pour compat).
- [ ] **Step 3:** dans `_poll_status`, si `ratio >= 0.98` et `current.extra` a `media_key` + `season`/`episode` → `library.mark_episode_watched(...)` une seule fois par lecture (flag `_watched_marked`). `_on_stop` garde `mark_watched(uri)` legacy.
- [ ] **Step 4-5:** tests + commit `feat(library): épisode marqué vu automatiquement à 98% de lecture`.

---

### Task 8: Intégration — recherche globale, i18n, sidebar, captures

**Files:**
- Modify: `pitare/ui/main_window.py` (`_on_global_search` inclut les works : titre de l'œuvre match → entrée locale avec `extra={"media_key":..., "local": True}`), `pitare/ui/sidebar.py`, `pitare/i18n.py` (nouvelles clés FR+EN : `nav.library`, `library.section.*`, `library.resume`, `library.next_episode`, `library.empty`, etc.), `pitare/ui/search_tab.py` (section « Ma bibliothèque » affiche aussi les œuvres)
- Test: `tests/test_i18n.py` (parité FR/EN automatique), `tests/test_ui_search_local.py`
- Delete/replace: `pitare/ui/history_view.py` et `tests/test_ui_history_view.py` (remplacés par `library_view`) — ou garder `history_view` si la section Historique de la nouvelle vue réutilise sa logique de dedup.

- [ ] Steps 1-5: tests i18n + search local passent ; commit `feat(library): intégration recherche globale, i18n FR/EN, sidebar « Bibliothèque »`.
- [ ] **Step 6:** régénérer les captures : `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py`, vérifier `gh run list --workflow screenshots.yml` au SHA courant ; commit `docs(screenshots): captures de la page Bibliothèque`.
- [ ] **Step 7:** README (nouvelle section Bibliothèque) ; commit `docs(readme): section Bibliothèque`.

---

## Self-review (done inline)

1. **Spec coverage:** favoris ✓ (T6), historique ✓ (T3/T8), suivi ✓ (T6), série en cours ✓ (T4), reprendre épisode en cours ✓ (T4), épisode suivant ✓ (T5), anime ✓ (clé `anilist:` T1, TMDB+ANI confirmé).
2. **Placeholders:** aucun — schéma JSON et signatures donnés ; la logique Qt des tâches 3-6 suit les patterns existants (`catalogue.py` cartes, `history_view.py` listes, signaux `play_requested`).
3. **Consistency:** `make_media_key` défini T1 et utilisé T2/T6/T7 ; `media_key` est la clé unique de `works` partout ; signaux `play_requested`/`open_media` identiques à ceux de `search_tab`.

## Execution handoff

Plan saved to `docs/superpowers/plans/2026-12-10-library-works-tracking.md`. Two execution options:

1. **Subagent-Driven (recommended)** — fresh subagent per task, review between tasks.
2. **Inline Execution** — execute tasks in this session with checkpoints.

Which approach?
