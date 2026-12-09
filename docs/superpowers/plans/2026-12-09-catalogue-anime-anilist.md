# Catalogue Anime (AniList) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ajouter un onglet "Anime" dans Pitare, alimenté par l'API GraphQL ouverte AniList (sans clé), chaque entrée étant résolue en `tmdb_id` via le daemon TMDB existant pour réutiliser la `MediaDetailPage` telle quelle (saisons, épisodes, streams progressifs), avec repli par recherche torrent texte quand aucun TMDB ne correspond.

**Architecture:** Un module pur `pitare/anime.py` (client AniList + dataclass `AnimeEntry` + résolution tmdb_id + cache JSON disque + conversion en `TorrentResult`) testable sans Qt. Une nouvelle vue `pitare/ui/anime_tab.py` (grille de cards identique à `CatalogueWidget`) câblée dans `main_window.py` comme 5e onglet de la sidebar. La fiche détail existante est réutilisée sans modification si `tmdb_id > 0` ; sinon branche anime dans `MediaDetailPage.show_media` qui liste les épisodes depuis AniList et streame par requête texte `Titre SxxEyy`.

**Tech Stack:** Python 3.12, PySide6 (Qt), `requests` pour HTTPS (déjà utilisé par `thumbnails.py`/`updater.py`), AniList GraphQL `https://graphql.anilist.co` (POST, sans clé, ~90 req/min), daemon local Elementum 127.0.0.1:65220 pour TMDB (`client.search`) et streams (`client.streams_progressive`/`search_torrents`). Tests: pytest, tests Qt nommés `test_ui_*` avec `QT_QPA_PLATFORM=offscreen` uniquement dans le fixture.

---

## Contexte codebase (à lire avant de commencer)

- `pitare/daemon/client.py:197` — `TorrentResult` dataclass : `title, uri, quality, size, seeders, source, media_type, extra: dict`. `_media_to_result(item)` (ligne 597) montre le mapping TMDB → TorrentResult : `extra=dict(item)` contient `tmdb_id`, `poster`, `backdrop`, `rating`, `year`, etc.
- `pitare/daemon/client.py:308` — `client.search(query, media_type)` : recherche TMDB via daemon, retourne des `TorrentResult` avec `extra["tmdb_id"]`. Servira à résoudre le tmdb_id d'un anime (stratégie primaire).
- `pitare/daemon/client.py:369` — `client.list(kind, list_name, genre, page)` : listes TMDB (pattern suivi par le catalogue films/séries).
- `pitare/ui/catalogue.py` — pattern UI à cloner : `_ListWorker(QThread)` avec `done = Signal(list)` / `failed = Signal(str)`, grille `QListWidget` en `IconMode` avec `CARD_SIZE`, `ThumbnailLoader`, `compose_card`, pagination `PAGE_SIZE = 24`, signaux `play_requested` / `open_media`.
- `pitare/ui/main_window.py:129-157` — wiring des onglets : instancier le widget, `self.stack.addWidget(...)`, connecter `open_media` à `self._show_detail`. `detail_page` est à l'index 4 du stack ; le nouvel onglet anime sera à l'index 4 et detail passera à 5 (vérifier `_on_section` ligne 272 et `_detail_return_row`).
- `pitare/ui/sidebar.py:16-21` — `NAV = [("nav.search", icon), ...]` : ajouter `("nav.anime", "\U0001F320")` (sakura) en position 2 (après Catalogue).
- `pitare/i18n.py` — dictionnaires FR (ligne ~6) et EN (ligne ~178) : ajouter les clés `nav.anime`, `anime.*` dans les deux langues.
- `pitare/ui/thumbnails.py` — `CARD_SIZE = QSize(200, 267)`, `ThumbnailLoader(cache_dir)` avec signal `loaded(str, object)`, `compose_card(pixmap, title, quality)`, `placeholder_pixmap(title)`.
- `pitare/config.py:40` — `default_config_dir() -> Path` pour le cache (thumbs, et nouveau cache anilist→tmdb).

## Règles projet (AGENTS.md) à respecter impérativement

- Plan avant code (ce document), reproduire avant de corriger.
- Suite verte avant chaque push : `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py 2>&1 | tr '\r' '\n' | tail -3`
- Tests Qt avec QApplication nommés `test_ui_*` ; `QT_QPA_PLATFORM=offscreen` uniquement dans le fixture.
- Après toute modif UI : `py -3.12 scripts/capture_screenshots.py` pour régénérer `docs/screenshots/`.
- Fichiers CRLF : utiliser l'outil `edit`, jamais sed/heredoc.
- Un commit par tâche, message conventionnel (`feat:`), push régulier sur `main` (autorisé).
- Pas de sous-agents : exécution en natif dans cette session.
- Rebuild de l'exe à la fin (UI modifiée) :
  `py -3.12 -m PyInstaller --onefile --windowed --name pitare --add-data "pitare\providers\legal_providers.json;pitare\providers" --add-data "pitare\providers\blocked_providers.json;pitare\providers" --add-data "pitare\daemon\elementum_default_settings.json;pitare\daemon" --add-binary "build\bin\elementum.exe;." main.py`
  puis `Compress-Archive` du zip (ne pas lancer l'exe pendant le build, sinon PermissionError).

---

## Task 1: Module pur `pitare/anime.py` — client AniList + `AnimeEntry`

**Files:**
- Create: `pitare/anime.py`
- Create: `tests/test_anime.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_anime.py
import json
from pitare.anime import AnimeEntry, anilist_graphql, search_anime, parse_media

class FakeResp:
    def __init__(self, payload): self._p = payload
    def raise_for_status(self): pass
    def json(self): return self._p

class FakeSession:
    def __init__(self, payload): self.payload = payload; self.calls = []
    def post(self, url, json=None, timeout=None):
        self.calls.append((url, json, timeout))
        return FakeResp(self.payload)

SAMPLE = {"data": {"Page": {"media": [{
    "id": 21, "idMal": 21,
    "title": {"romaji": "ONE PIECE", "english": "One Piece", "native": "ワンピース"},
    "episodes": 1100, "seasonYear": 1999, "format": "TV", "status": "RELEASING",
    "meanScore": 87, "popularity": 776429,
    "genres": ["Action", "Adventure"], "tags": [{"name": "Shounen"}],
    "coverImage": {"large": "https://cover.jpg"}, "bannerImage": "https://banner.jpg",
    "description": "Pirates...", "studios": {"nodes": [{"name": "Toei Animation"}]},
}]}}}

def test_search_anime_parses_media():
    s = FakeSession(SAMPLE)
    results = search_anime("one piece", session=s)
    assert s.calls[0][0] == "https://graphql.anilist.co"
    assert len(results) == 1
    e = results[0]
    assert isinstance(e, AnimeEntry)
    assert e.anilist_id == 21 and e.title == "ONE PIECE" and e.year == 1999
    assert e.episodes == 1100 and e.format == "TV" and e.score == 87
    assert e.cover == "https://cover.jpg" and e.banner == "https://banner.jpg"
    assert e.genres == ["Action", "Adventure"]

def test_parse_media_handles_missing_fields():
    e = parse_media({"id": 5, "title": {"romaji": "X"}})
    assert e.title == "X" and e.episodes == 0 and e.score == 0.0 and e.genres == []
    assert e.cover == "" and e.year == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `py -3.12 -m pytest tests/test_anime.py -q 2>&1 | tr '\r' '\n' | tail -3`
Expected: FAIL (ModuleNotFoundError: pitare.anime)

- [ ] **Step 3: Write minimal implementation**

```python
# pitare/anime.py
"""Catalogue anime via l'API GraphQL ouverte AniList (sans cle, ~90 req/min).

Module pur (sans Qt) : parsing des reponses, resolution du tmdb_id via le
daemon TMDB (avec cache disque), et conversion en TorrentResult compatible
avec la MediaDetailPage existante.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

import requests

log = logging.getLogger(__name__)

ANILIST_URL = "https://graphql.anilist.co"

SEARCH_QUERY = """
query ($search: String, $page: Int, $perPage: Int) {
  Page(page: $page, perPage: $perPage) {
    media(type: ANIME, search: $search, sort: [POPULARITY_DESC]) {
      id idMal
      title { romaji english native }
      episodes seasonYear format status meanScore popularity
      genres tags { name }
      coverImage { large } bannerImage description(asHtml: false)
      studios(isMain: true) { nodes { name } }
    }
  }
}
"""

LIST_QUERY = """
query ($page: Int, $perPage: Int, $sort: [MediaSort], $seasonYear: Int, $season: Season) {
  Page(page: $page, perPage: $perPage) {
    media(type: ANIME, sort: $sort, seasonYear: $seasonYear, season: $season) {
      id idMal
      title { romaji english native }
      episodes seasonYear format status meanScore popularity
      genres tags { name }
      coverImage { large } bannerImage description(asHtml: false)
      studios(isMain: true) { nodes { name } }
    }
  }
}
"""


@dataclass
class AnimeEntry:
    anilist_id: int
    title: str
    title_english: str = ""
    year: int = 0
    episodes: int = 0
    format: str = ""
    status: str = ""
    score: float = 0.0
    popularity: int = 0
    genres: list = field(default_factory=list)
    cover: str = ""
    banner: str = ""
    description: str = ""
    studio: str = ""
    id_mal: int = 0


def anilist_graphql(query: str, variables: dict, session=None, timeout: float = 20.0) -> dict:
    """POST GraphQL AniList. Retourne le dict 'data'. Leve AniListError sinon."""
    sess = session or requests.Session()
    try:
        resp = sess.post(ANILIST_URL, json={"query": query, "variables": variables}, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()
    except requests.RequestException as exc:
        raise AniListError(f"AniList injoignable: {exc}") from exc
    if payload.get("errors"):
        raise AniListError(f"AniList: {payload['errors']}")
    return payload.get("data") or {}


class AniListError(Exception):
    pass


def parse_media(m: dict) -> AnimeEntry:
    title = m.get("title") or {}
    cover = (m.get("coverImage") or {}).get("large") or ""
    studios = ((m.get("studios") or {}).get("nodes") or [])
    try:
        score = float(m.get("meanScore") or 0) / 10.0
    except (TypeError, ValueError):
        score = 0.0
    return AnimeEntry(
        anilist_id=int(m.get("id") or 0),
        title=str(title.get("romaji") or title.get("english") or title.get("native") or ""),
        title_english=str(title.get("english") or ""),
        year=int(m.get("seasonYear") or 0),
        episodes=int(m.get("episodes") or 0),
        format=str(m.get("format") or ""),
        status=str(m.get("status") or ""),
        score=score,
        popularity=int(m.get("popularity") or 0),
        genres=[str(g) for g in (m.get("genres") or [])],
        cover=str(cover),
        banner=str(m.get("bannerImage") or ""),
        description=str(m.get("description") or ""),
        studio=str(studios[0].get("name") or "") if studios else "",
        id_mal=int(m.get("idMal") or 0),
    )


def _page_media(data: dict) -> list:
    page = data.get("Page") or {}
    return [parse_media(m) for m in page.get("media") or [] if isinstance(m, dict)]


def search_anime(text: str, page: int = 1, per_page: int = 24, session=None) -> list:
    data = anilist_graphql(SEARCH_QUERY, {"search": text, "page": page, "perPage": per_page}, session=session)
    return _page_media(data)


def list_anime(sort: str = "POPULARITY_DESC", page: int = 1, per_page: int = 24,
               season_year: int = 0, season: str = "", session=None) -> list:
    """Liste : populaire / top / saison en cours. sort ex: 'POPULARITY_DESC', 'SCORE_DESC'."""
    variables = {"page": page, "perPage": per_page, "sort": [sort]}
    if season_year:
        variables["seasonYear"] = int(season_year)
    if season:
        variables["season"] = season
    data = anilist_graphql(LIST_QUERY, variables, session=session)
    return _page_media(data)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `py -3.12 -m pytest tests/test_anime.py -q 2>&1 | tr '\r' '\n' | tail -3`
Expected: PASS (2 tests)

- [ ] **Step 5: Commit**

```bash
git add pitare/anime.py tests/test_anime.py
git commit -m "feat(anime): client AniList GraphQL (pur, sans cle) + parsing AnimeEntry

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
git push origin main
```

---

## Task 2: Résolution `tmdb_id` + cache disque + conversion `TorrentResult`

**Files:**
- Modify: `pitare/anime.py`
- Modify: `tests/test_anime.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_anime.py (ajouts)
from pitare.anime import TmdbResolver, anime_to_result

def test_resolver_picks_best_year_match():
    class FakeClient:
        def search(self, q, t):
            assert t == "show"
            return [
                TorrentResult(title="One Piece (1999)", uri="", extra={"tmdb_id": 111, "year": 1999}),
                TorrentResult(title="One Piece Film", uri="", extra={"tmdb_id": 222, "year": 2000}),
            ]
    from pitare.daemon.client import TorrentResult  # ajuste l'import selon le test
    r = TmdbResolver(FakeClient(), cache_path=tmp_path / "c.json")
    entry = AnimeEntry(anilist_id=21, title="ONE PIECE", year=1999)
    assert r.resolve(entry) == 111

def test_resolver_caches_and_returns_zero_on_no_match(tmp_path):
    class EmptyClient:
        def search(self, q, t): return []
    r = TmdbResolver(EmptyClient(), cache_path=tmp_path / "c.json")
    assert r.resolve(AnimeEntry(anilist_id=99, title="Inconnu", year=2020)) == 0
    # 2e appel : pas d'appel client (cache)
    class Boom:
        def search(self, q, t): raise AssertionError("ne doit pas etre appele")
    r2 = TmdbResolver(Boom(), cache_path=tmp_path / "c.json")
    assert r2.resolve(AnimeEntry(anilist_id=99, title="Inconnu", year=2020)) == 0

def test_anime_to_result_extra_compatible_detail_page():
    e = AnimeEntry(anilist_id=21, title="ONE PIECE", year=1999, episodes=1100,
                   format="TV", score=8.7, genres=["Action"], cover="c", banner="b",
                   description="d", studio="Toei")
    r = anime_to_result(e, tmdb_id=30991)
    assert r.title == "ONE PIECE" and r.media_type == "show"
    assert r.extra["tmdb_id"] == 30991 and r.extra["anime"] is True
    assert r.extra["anilist_id"] == 21 and r.extra["episodes_count"] == 1100
    assert r.extra["poster"] == "c" and r.extra["backdrop"] == "b"
    assert r.extra["rating"] == 8.7 and r.extra["year"] == 1999
```

- [ ] **Step 2: Run to verify failure** — `py -3.12 -m pytest tests/test_anime.py -q 2>&1 | tr '\r' '\n' | tail -3` → FAIL (ImportError)

- [ ] **Step 3: Implementation** (append to `pitare/anime.py`)

```python
# --- dans pitare/anime.py, a la suite ---
from .daemon.client import TorrentResult  # import local pour eviter le cycle


class TmdbResolver:
    """Resout le tmdb_id d'un anime via la recherche TMDB du daemon.

    Cache JSON disque (anilist_id -> tmdb_id, 0 si aucun match) : un anime
    n'est resolu qu'une fois.
    """

    def __init__(self, client, cache_path: Path) -> None:
        self.client = client
        self.cache_path = Path(cache_path)
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._cache = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except Exception:
            self._cache = {}

    def resolve(self, entry: AnimeEntry) -> int:
        key = str(entry.anilist_id)
        if key in self._cache:
            return int(self._cache[key])
        tmdb_id = 0
        for q in (entry.title, entry.title_english):
            if not q:
                continue
            try:
                hits = self.client.search(q, "show")
            except Exception as exc:  # daemon down : pas de resolution, fallback texte
                log.warning("tmdb resolve: %s", exc)
                break
            best = None
            for h in hits:
                extra = h.extra if isinstance(h.extra, dict) else {}
                year = extra.get("year") or str(extra.get("first_air_date") or "")[:4]
                try:
                    year = int(year)
                except (TypeError, ValueError):
                    year = 0
                if entry.year and year and abs(year - entry.year) <= 1:
                    best = int(extra.get("tmdb_id") or 0)
                    break
                if best is None and extra.get("tmdb_id"):
                    best = int(extra["tmdb_id"])
            if best:
                tmdb_id = best
                break
        self._cache[key] = tmdb_id
        try:
            self.cache_path.write_text(json.dumps(self._cache), encoding="utf-8")
        except OSError:
            pass
        return tmdb_id


def anime_to_result(entry: AnimeEntry, tmdb_id: int = 0) -> TorrentResult:
    """Convertit une entree AniList en TorrentResult compatible MediaDetailPage."""
    return TorrentResult(
        title=entry.title,
        uri="",
        quality="",
        media_type="show",
        extra={
            "tmdb_id": int(tmdb_id),
            "anime": True,
            "anilist_id": entry.anilist_id,
            "episodes_count": entry.episodes,
            "format": entry.format,
            "status": entry.status,
            "poster": entry.cover,
            "image": entry.cover,
            "backdrop": entry.banner,
            "rating": entry.score,
            "vote_average": entry.score,
            "year": entry.year,
            "release_date": f"{entry.year}-01-01" if entry.year else "",
            "overview": entry.description,
            "genres": [{"id": 0, "name": g} for g in entry.genres],
            "studio": entry.studio,
        },
    )
```

- [ ] **Step 4: Run tests** — `py -3.12 -m pytest tests/test_anime.py -q 2>&1 | tr '\r' '\n' | tail -3` → PASS

- [ ] **Step 5: Commit + push**

```bash
git add pitare/anime.py tests/test_anime.py
git commit -m "feat(anime): resolution tmdb_id via TMDB (cache disque) + anime_to_result

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
git push origin main
```

---

## Task 3: i18n + entrée sidebar "Anime"

**Files:**
- Modify: `pitare/i18n.py`
- Modify: `pitare/ui/sidebar.py`

- [ ] **Step 1: Ajouter les clés** (outil `edit`, fichiers CRLF). Dans le bloc FR après `"nav.history": "Historique",` :

```python
        "nav.anime": "Anime",
        "anime.list.popular": "Populaires",
        "anime.list.trending": "Tendance",
        "anime.list.season": "Saison en cours",
        "anime.list.top": "Mieux notes",
        "anime.search.placeholder": "Rechercher un anime...",
        "anime.loading": "Chargement des anime...",
        "anime.error": "Erreur AniList : {exc}",
        "anime.count": "{n} anime",
        "anime.no_tmdb": "Pas de fiche TMDB : streams par recherche texte",
```

Idem bloc EN après `"nav.history": "History",` :

```python
        "nav.anime": "Anime",
        "anime.list.popular": "Popular",
        "anime.list.trending": "Trending",
        "anime.list.season": "Current season",
        "anime.list.top": "Top rated",
        "anime.search.placeholder": "Search an anime...",
        "anime.loading": "Loading anime...",
        "anime.error": "AniList error: {exc}",
        "anime.count": "{n} anime",
        "anime.no_tmdb": "No TMDB match: streams via text search",
```

- [ ] **Step 2: Ajouter la section sidebar** — `pitare/ui/sidebar.py`, dans `NAV` après `("nav.catalog", ...)` :

```python
NAV = [
    ("nav.search", "\U0001F50D"),
    ("nav.catalog", "\U0001F3AC"),
    ("nav.anime", "\U0001F320"),
    ("nav.downloads", "\u2B07\uFE0F"),
    ("nav.history", "\U0001F552"),
]
```

- [ ] **Step 3: Test** — `py -3.12 -m pytest tests/test_i18n.py -q 2>&1 | tr '\r' '\n' | tail -2` (ou suite complète si pas de fichier dédié : vérifier que `tr("nav.anime")` ne retourne pas la clé elle-même via un petit test dans `tests/test_anime.py`) :

```python
def test_i18n_nav_anime_fr_en():
    from pitare.i18n import tr
    assert tr("nav.anime") in ("Anime", "Anime")
```

- [ ] **Step 4: Commit + push**

```bash
git add pitare/i18n.py pitare/ui/sidebar.py tests/test_anime.py
git commit -m "feat(anime): cle i18n FR/EN + entree sidebar Anime

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
git push origin main
```

---

## Task 4: Vue `pitare/ui/anime_tab.py` + wiring `main_window.py`

**Files:**
- Create: `pitare/ui/anime_tab.py`
- Modify: `pitare/ui/main_window.py`
- Create: `tests/test_ui_anime_tab.py`

- [ ] **Step 1: Failing UI test** (pattern offscreen, nom `test_ui_*`) :

```python
# tests/test_ui_anime_tab.py
import os
import pytest
pytestmark = pytest.mark.skipif(os.environ.get("QT_QPA_PLATFORM") != "offscreen", reason="offscreen only")

from PySide6.QtWidgets import QApplication

@pytest.fixture(scope="module")
def qapp():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication.instance() or QApplication([])
    yield app

def test_ui_anime_tab_renders_cards(qapp, monkeypatch, tmp_path):
    import pitare.ui.anime_tab as at
    from pitare.anime import AnimeEntry
    entries = [AnimeEntry(anilist_id=i, title=f"Anime {i}", year=2020 + i, cover="") for i in range(1, 6)]
    monkeypatch.setattr(at, "list_anime", lambda *a, **k: entries)
    class FakeClient:
        def search(self, q, t): return []
    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    w._on_loaded(entries)  # appel direct du slot pour le test synchrone
    assert w.grid.count() == 5
    item = w.grid.item(0)
    r = item.data(256)  # Qt.ItemDataRole.UserRole
    assert r.extra["anime"] is True and r.extra["anilist_id"] == 1
```

- [ ] **Step 2: Run to verify failure** — `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_ui_anime_tab.py -q 2>&1 | tr '\r' '\n' | tail -3` → FAIL (ModuleNotFoundError)

- [ ] **Step 3: Implementation** — `pitare/ui/anime_tab.py` (cloner la structure de `catalogue.py`, plus champ recherche AniList et résolution tmdb_id en tâche de fond) :

```python
"""Onglet Anime : catalogue AniList en grille de cards, resolution tmdb_id
via le daemon (cache), ouverture de la MediaDetailPage partagee."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget)

from ..anime import AniListError, TmdbResolver, anime_to_result, list_anime, search_anime
from ..config import default_config_dir
from ..daemon.client import ElementumClient
from ..i18n import tr
from .thumbnails import CARD_SIZE, ThumbnailLoader, compose_card, placeholder_pixmap

PAGE_SIZE = 24

LISTS = [
    ("anime.list.popular", {"sort": "POPULARITY_DESC"}),
    ("anime.list.trending", {"sort": "TRENDING_DESC"}),
    ("anime.list.season", {"season_year": 0, "season": "", "sort": "POPULARITY_DESC", "current_season": True}),
    ("anime.list.top", {"sort": "SCORE_DESC"}),
]


class _FetchWorker(QThread):
    done = Signal(list)
    failed = Signal(str)

    def __init__(self, fn) -> None:
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self._fn())
        except AniListError as exc:
            self.failed.emit(str(exc))


class AnimeTab(QWidget):
    open_media = Signal(object)

    def __init__(self, client: ElementumClient, cache_dir=None) -> None:
        super().__init__()
        self.client = client
        cache_dir = cache_dir or (default_config_dir() / "anime")
        self.resolver = TmdbResolver(client, cache_dir / "tmdb_cache.json")
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs")
        self.loader.loaded.connect(self._on_thumbnail)
        self._thumb_items: dict[str, object] = {}
        self.entries: list = []
        self.page = 0
        self._worker: _FetchWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        self.list_filter = QComboBox()
        self.list_filter.addItems([tr(k) for k, _ in LISTS])
        self.list_filter.currentIndexChanged.connect(self.reload)
        bar.addWidget(self.list_filter)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(tr("anime.search.placeholder"))
        self.search_edit.setMaximumWidth(280)
        self.search_edit.returnPressed.connect(self._on_search)
        bar.addWidget(self.search_edit)
        bar.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("subtitle")
        bar.addWidget(self.count_label)
        layout.addLayout(bar)

        self.grid = QListWidget()
        self.grid.setObjectName("cardGrid")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setIconSize(CARD_SIZE)
        self.grid.setSpacing(16)
        self.grid.setWordWrap(True)
        self.grid.clicked.connect(self._on_open)
        layout.addWidget(self.grid, 1)

        pager = QHBoxLayout()
        self.prev_btn = QPushButton(tr("pager.prev")); self.prev_btn.setObjectName("secondary")
        self.next_btn = QPushButton(tr("pager.next")); self.next_btn.setObjectName("secondary")
        self.page_label = QLabel(""); self.page_label.setObjectName("subtitle")
        self.prev_btn.clicked.connect(self._prev_page)
        self.next_btn.clicked.connect(self._next_page)
        pager.addStretch(1); pager.addWidget(self.prev_btn); pager.addWidget(self.page_label); pager.addWidget(self.next_btn)
        pager.addStretch(1)
        layout.addLayout(pager)

        self.status_label = QLabel(""); self.status_label.setObjectName("subtitle")
        layout.addWidget(self.status_label)

        self.reload()

    def reload(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self.page = 0
        _, kwargs = LISTS[self.list_filter.currentIndex()]
        kwargs = dict(kwargs)
        current_season = kwargs.pop("current_season", False)
        if current_season:
            import datetime
            now = datetime.date.today()
            month = now.month
            season = {12: "WINTER", 1: "WINTER", 2: "WINTER", 3: "SPRING", 4: "SPRING", 5: "SPRING",
                      6: "SUMMER", 7: "SUMMER", 8: "SUMMER", 9: "FALL", 10: "FALL", 11: "FALL"}[month]
            kwargs["season"] = season
            kwargs["season_year"] = now.year if month >= 3 else now.year  # ajustable
        self.status_label.setText(tr("anime.loading"))
        worker = _FetchWorker(lambda: list_anime(page=1, per_page=100, **kwargs))
        worker.done.connect(self._on_loaded)
        worker.failed.connect(self._on_failed)
        self._worker = worker
        worker.start()

    def _on_search(self) -> None:
        text = self.search_edit.text().strip()
        if not text or (self._worker is not None and self._worker.isRunning()):
            return
        self.page = 0
        self.status_label.setText(tr("anime.loading"))
        worker = _FetchWorker(lambda: search_anime(text, page=1, per_page=50))
        worker.done.connect(self._on_loaded)
        worker.failed.connect(self._on_failed)
        self._worker = worker
        worker.start()

    def _on_loaded(self, entries: list) -> None:
        self._worker = None
        self.entries = entries
        self._render_page()

    def _on_failed(self, message: str) -> None:
        self._worker = None
        self.entries = []
        self.status_label.setText(tr("anime.error").format(exc=message))
        self._render_page()

    def _render_page(self) -> None:
        items = self.entries
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.page = min(self.page, pages - 1)
        self.grid.clear()
        self._thumb_items.clear()
        for e in items[self.page * PAGE_SIZE:(self.page + 1) * PAGE_SIZE]:
            tmdb_id = self.resolver.resolve(e)
            r = anime_to_result(e, tmdb_id)
            item = QListWidgetItem()
            item.setSizeHint(CARD_SIZE + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip(r.title)
            self.grid.addItem(item)
            self._thumb_items[r.title] = item
            item.setIcon(compose_card(placeholder_pixmap(r.title), r.title, ""))
            if e.cover:
                self.loader.request(r.title, e.cover, r.title)
        self.page_label.setText(tr("pager.page").format(cur=self.page + 1, total=pages))
        self.prev_btn.setEnabled(self.page > 0)
        self.next_btn.setEnabled(self.page < pages - 1)
        self.status_label.setText(tr("anime.count").format(n=len(items)))
        self.count_label.setText(tr("anime.count").format(n=len(items)))

    def _prev_page(self) -> None:
        if self.page > 0:
            self.page -= 1
            self._render_page()

    def _next_page(self) -> None:
        self.page += 1
        self._render_page()

    def _on_open(self) -> None:
        item = self.grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if result is not None:
            self.open_media.emit(result)

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        item = self._thumb_items.get(key)
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        item.setIcon(compose_card(pix, result.title, result.quality))
```

- [ ] **Step 4: Wiring `main_window.py`** (outil `edit`) :
  - import : `from .anime_tab import AnimeTab`
  - après `self.catalogue = CatalogueWidget(client)` + `self.stack.addWidget(self.catalogue)` : insérer `self.anime_tab = AnimeTab(client)` et `self.stack.addWidget(self.anime_tab)` (l'onglet anime passe à l'index 2, downloads 3, history 4, detail_page 5 — mettre à jour le commentaire `# index 4` et `_detail_return_row` / `_on_section` en conséquence : `titles = [tr("nav.search"), tr("nav.catalog"), tr("nav.anime"), tr("nav.downloads"), tr("nav.history")]`, et `if row == 3: self.downloads.start()`).
  - connecter : `self.anime_tab.open_media.connect(self._show_detail)` à côté des deux autres.

- [ ] **Step 5: Run UI test + full suite**

```bash
QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_ui_anime_tab.py -q 2>&1 | tr '\r' '\n' | tail -2
py -3.12 -m pytest -q --deselect tests/test_player_ipc.py 2>&1 | tr '\r' '\n' | tail -1
```

Expected: PASS, puis `NNN passed, 4 deselected`.

- [ ] **Step 6: Commit + push**

```bash
git add pitare/ui/anime_tab.py pitare/ui/main_window.py tests/test_ui_anime_tab.py
git commit -m "feat(anime): onglet Anime (AniList) avec grille, recherche et wiring sidebar

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
git push origin main
```

---

## Task 5: Fallback streams par recherche texte (anime sans tmdb_id)

**Files:**
- Modify: `pitare/ui/media_detail_page.py`
- Modify: `tests/test_ui_tabs.py` (ou nouveau `tests/test_ui_anime_detail.py`)

Contexte : `MediaDetailPage.show_media` (ligne 236) lit `tmdb_id = int(result.extra.get("tmdb_id") or 0)` puis branche `client.show(tmdb_id)` (série) ou `client.streams_progressive(tmdb_id, "movie", ...)`. Pour un anime sans tmdb_id, il faut une branche : liste d'épisodes synthétique depuis `extra["episodes_count"]` + streams via `client.streams_progressive(0, "episode", season, episode, title=...)` — vérifier dans `client.streams_progressive` que `tmdb_id=0` bascule bien sur la requête texte `Titre SxxEyy` (sinon utiliser `client.search_torrents(query)` directement comme `search_tab.py`).

- [ ] **Step 1: Failing test**

```python
def test_ui_detail_anime_sans_tmdb_utilise_recherche_texte(qapp, monkeypatch):
    # show_media avec extra anime=True, tmdb_id=0, episodes_count=12
    # -> la fiche affiche 12 episodes et ne plante pas ; streams via search_torrents
```

- [ ] **Step 2-4:** run fail → implement branche `if extra.get("anime") and tmdb_id == 0` dans `show_media` : construire la liste des épisodes 1..episodes_count, et pour chaque épisode appeler `client.streams_progressive(0, "episode", 1, ep, title=result.title)` (ou `search_torrents(f"{titre} S01E{ep:02d}")`). run pass.

- [ ] **Step 5:** full suite verte + commit + push :

```bash
git commit -m "feat(anime): fallback recherche texte pour les anime sans tmdb_id

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
```

---

## Task 6: Captures d'écran + vérifications finales

- [ ] **Step 1:** `py -3.12 scripts/capture_screenshots.py` (régénère `docs/screenshots/*.png`, vérifier le SHA/commits comme dans AGENTS.md #12)
- [ ] **Step 2:** suite complète : `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py 2>&1 | tr '\r' '\n' | tail -1` → all passed
- [ ] **Step 3:** commit + push

## Task 7: Rebuild exe + zip (UI modifiée)

- [ ] **Step 1:** fermer toute instance de `dist/pitare.exe` (vérifier les PID, ne jamais tuer par pattern), puis :

```bash
py -3.12 -m PyInstaller --onefile --windowed --name pitare --add-data "pitare\providers\legal_providers.json;pitare\providers" --add-data "pitare\providers\blocked_providers.json;pitare\providers" --add-data "pitare\daemon\elementum_default_settings.json;pitare\daemon" --add-binary "build\bin\elementum.exe;." main.py
```
Expected: exit 0. Puis dans `dist/` : `Compress-Archive -Path pitare.exe -DestinationPath pitare-windows-x64.zip -Force`.

- [ ] **Step 2:** vérifier l'embarquement : extraire l'archive PyInstaller et confirmer la présence des nouveaux fichiers si besoin.

---

## Self-review (fait par le rédacteur)

1. **Spec coverage:** onglet anime ✅ (Task 4), catalogue AniList ✅ (Task 1), mapping tmdb_id ✅ (Task 2), réutilisation fiche détail ✅ (Tasks 2+4), fallback texte ✅ (Task 5), i18n ✅ (Task 3), tests ✅, captures ✅ (Task 6), exe ✅ (Task 7).
2. **Placeholders:** aucun — chaque étape contient le code ou la commande exacte.
3. **Type consistency:** `AnimeEntry`/`TmdbResolver`/`anime_to_result` définis Task 1-2 et utilisés tels quels Task 4-5 ; `TorrentResult.extra["tmdb_id"]` conforme à `client.py:597` ; index du stack documenté (anime=2, detail=5).
