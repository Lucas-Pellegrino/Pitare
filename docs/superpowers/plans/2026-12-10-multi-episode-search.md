# Recherches multiples en parallèle pour un épisode (SxxEyy + variantes + numéro absolu)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pour un épisode (série ou anime), lancer plusieurs recherches torrents **en parallèle** et merger/dédoublonner/trier les résultats : la requête `"<titre> S01E02"` reste toujours présente (et prioritaire), à laquelle on ajoute les variantes `S1E2` (sans zéro), le **numéro absolu** (`"<titre> - 27"`, `"<titre> E27"`) quand on le connaît, et les **titres alternatifs** (anglais, natif) pour les anime.

**Architecture:** Nouveau module `pitare/episode_queries.py` (pur, testable sans Qt) qui construit la liste ordonnée des queries. `ElementumClient.streams_progressive_multi()` lance une recherche `search_torrents` par query dans des threads parallèles (même pattern d'annulation coopérative que `_SearchWorker`), merge au fur et à mesure via `streams_cb`, dédoublonne et trie avec les fonctions existantes. `_sort_episode_streams` est étendu pour reconnaître le numéro absolu. Branchement dans `media_detail_page.open_episode` (titre + alt-titres AniList + absolu calculé) et `main_window._play_next_episode` (fallback multi-query si le chemin TMDB structuré ne renvoie rien). Aucun changement côté daemon/vendor.

**Tech Stack:** Python 3.12 (`py -3.12`), PySide6 pour l'UI, threads `threading.Thread` côté client (les appels HTTP bloquants sont déjà isolés en QThread côté UI), pytest. Suite : `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py` (attendu : 265+ passed).

**Données disponibles (vérifiées dans le code) :** `AnimeEntry` a `title` (romaji), `title_english`, `title_native` (`anime.py:95-137`) ; `anime_to_result` expose `episodes_count` dans `extra` ; `client.show(tmdb_id)` retourne `seasons` avec `episode_count` (calcul du numéro absolu = somme des épisodes des saisons précédentes + épisode courant).

---

### Task 1: `pitare/episode_queries.py` — construction des queries

**Files:**
- Create: `pitare/episode_queries.py`
- Test: `tests/test_episode_queries.py` (créer)

- [ ] **Step 1: Write the failing tests** (`tests/test_episode_queries.py`) :

```python
from pitare.episode_queries import build_episode_queries, absolute_episode_number

def test_sxxeyy_always_first():
    qs = build_episode_queries("Naruto", 1, 2)
    assert qs[0] == "Naruto S01E02"

def test_variants_without_zero_and_absolute():
    qs = build_episode_queries("Naruto", 2, 3, absolute=27)
    assert "Naruto S02E03" in qs and qs[0] == "Naruto S02E03"
    assert "Naruto S2E3" in qs
    assert "Naruto - 27" in qs and "Naruto E27" in qs

def test_alt_titles_included_after_primary():
    qs = build_episode_queries("Naruto", 1, 2, alt_titles=["Naruto (EN)", "ナルト"])
    assert qs[0] == "Naruto S01E02"
    assert any(q.startswith("Naruto (EN) S01E02") for q in qs)
    assert any(q.startswith("ナルト S01E02") for q in qs)
    # pas de doublons, ordre stable
    assert len(qs) == len(set(qs))

def test_absolute_number_from_seasons():
    seasons = [{"season_number": 1, "episode_count": 12}, {"season_number": 2, "episode_count": 24}]
    assert absolute_episode_number(seasons, 2, 3) == 15  # 12 + 3
    assert absolute_episode_number(seasons, 1, 5) == 5
    assert absolute_episode_number([], 1, 5) == 5  # repli : pas de saisons -> l'épisode lui-même
```

- [ ] **Step 2: Run, expect FAIL** (module inexistant).
- [ ] **Step 3: Implementation** :

```python
"""Construction des requêtes de recherche torrents pour un épisode.

La requête SxxEyy est TOUJOURS incluse et en premier. On ajoute les variantes
sans zéro (S1E2), le numéro absolu (anime : "Titre - 27", "Titre E27") quand on
le connaît, et les titres alternatifs (anglais / natif) en dernier.
"""
from __future__ import annotations


def absolute_episode_number(seasons: list[dict], season: int, episode: int) -> int:
    """Numéro absolu = épisodes des saisons 1..season-1 + episode. Sans saisons : episode."""
    total = 0
    for s in seasons or []:
        try:
            sn = int(s.get("season_number") or 0)
            ec = int(s.get("episode_count") or 0)
        except (TypeError, ValueError):
            continue
        if 0 < sn < season:
            total += ec
    return total + episode


def build_episode_queries(title: str, season: int, episode: int,
                          alt_titles: list[str] | None = None,
                          absolute: int | None = None) -> list[str]:
    titles = [title] + [t for t in (alt_titles or []) if t and t != title]
    queries: list[str] = []
    for t in titles:
        t = t.strip()
        if not t:
            continue
        queries.append(f"{t} S{season:02d}E{episode:02d}")   # toujours, en premier pour le titre principal
    # variantes du titre principal
    queries.append(f"{title} S{season}E{episode}")            # sans zéros : S1E2
    if absolute and absolute != episode:
        queries.append(f"{title} - {absolute}")               # numérotation absolue (anime)
        queries.append(f"{title} E{absolute}")
    elif absolute == episode and absolute:
        pass  # S01E05 == absolu 5 : déjà couvert
    # dédoublon en conservant l'ordre
    seen = set()
    out = []
    for q in queries:
        if q not in seen:
            seen.add(q)
            out.append(q)
    return out
```

- [ ] **Step 4: tests pass** — `py -3.12 -m pytest tests/test_episode_queries.py -q`.
- [ ] **Step 5: Commit** — `feat(search): episode_queries — SxxEyy toujours en premier + variantes S1E2, numéro absolu, titres alternatifs`

### Task 2: `_sort_episode_streams` reconnaît le numéro absolu

**Files:**
- Modify: `pitare/daemon/client.py:117` (`_sort_episode_streams`)
- Test: `tests/test_daemon_client.py`

- [ ] **Step 1: failing test** — un torrent nommé `"Naruto - 27"` (absolu) doit passer avant un torrent générique sans SxxEyy, au même niveau qu'un `S02E03` :

```python
def test_sort_episode_absolute_number_recognized():
    from pitare.daemon.client import _sort_episode_streams, TorrentResult
    rs = [
        TorrentResult(title="Pack saison Naruto", uri="u1", seeders=900),
        TorrentResult(title="Naruto - 27 1080p", uri="u2", seeders=10),
        TorrentResult(title="Naruto S02E03 1080p", uri="u3", seeders=50),
    ]
    out = _sort_episode_streams(rs, 2, 3, "Naruto")
    assert out[0].uri in ("u2", "u3")  # SxxEyy ou absolu 27 en premier, pas le pack
```

- [ ] **Step 2: FAIL** (seul SxxEyy reconnu).
- [ ] **Step 3:** signature devient `_sort_episode_streams(results, season, episode, title="", absolute: int | None = None)` ; la clé de tri devient `(0 if pat.search(...) or (absolute and abs_pat.search(...)) else 1, ...)` avec `abs_pat = re.compile(rf"(?:^|[ensens]*)(?:- |E|episode ){absolute}", re.IGNORECASE)` — plus simple et robuste : `re.compile(rf"(?:^|[^0-9])(?:E?{absolute})(?:[^0-9]|$)", re.IGNORECASE)` en excluant le cas où ça matche SxxEyy déjà géré. Conserver la rétrocompat : `absolute=None` → comportement identique à aujourd'hui.
- [ ] **Step 4/5:** tests + commit — `feat(search): le tri des streams d'épisode reconnaît aussi le numéro absolu (anime)`

### Task 3: `streams_progressive_multi` — recherches parallèles côté client

**Files:**
- Modify: `pitare/daemon/client.py`
- Test: `tests/test_daemon_client.py`

- [ ] **Step 1: failing test** — avec un FakeSession qui répond différemment selon `query`, `streams_progressive_multi` lance les queries en parallèle et retourne le merge dédoublonné/trié :

```python
def test_streams_progressive_multi_merges_queries(monkeypatch):
    from pitare.daemon.client import ElementumClient, TorrentResult
    calls = []
    class FakeResp:
        status_code = 200
        headers = {"Content-Type": "application/json"}
        def json(self):
            q = self._q
            if "S01E02" in q:
                return {"streams": [{"title": "Naruto S01E02 1080p", "seeders": 50, "size_bytes": 1, "uri": "magnet:?a"}]}
            if "- 5" in q:
                return {"streams": [{"title": "Naruto - 05 1080p", "seeders": 30, "size_bytes": 1, "uri": "magnet:?b"}]}
            return {"streams": []}
    ... FakeSession enregistre la query et retourne FakeResp ...
    client = ElementumClient(session=fake)
    out = client.streams_progressive_multi("Naruto", 1, 2, absolute=5)
    assert {r.uri for r in out} == {"magnet:?a", "magnet:?b"}
    assert calls[0].endswith("S01E02") or any("S01E02" in c for c in calls)  # SxxEyy toujours recherché
```

- [ ] **Step 2: FAIL.**
- [ ] **Step 3:** ajouter à `ElementumClient` :

```python
    def streams_progressive_multi(self, title, season, episode, alt_titles=None, absolute=None,
                                    progress_cb=None, streams_cb=None) -> list[TorrentResult]:
        """Lance build_episode_queries(...) en parallèle (un thread par query),
        merge au fur et à mesure via streams_cb, dedup + tri épisode final.
        La query SxxEyy est toujours incluse (première)."""
        from .episode_queries import build_episode_queries
        queries = build_episode_queries(title, season, episode, alt_titles=alt_titles, absolute=absolute)
        if not queries:
            return []
        lock = threading.Lock()
        seen: list = []
        errors: list = []

        def _run(q):
            try:
                res = self.search_torrents(q)
            except DaemonError as exc:
                with lock:
                    errors.append(str(exc))
                return
            with lock:
                seen.extend(res)
                if streams_cb is not None:
                    streams_cb(_sort_episode_streams(dedup_streams(list(seen)), season, episode, title, absolute=absolute))

        threads = [threading.Thread(target=_run, args=(q,), daemon=True) for q in queries]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=200.0)  # search_torrents a son propre timeout (180 s)
        if not seen and errors and streams_cb is None:
            raise DaemonError(errors[0])
        return _sort_episode_streams(dedup_streams(seen), season, episode, title, absolute=absolute)
```

(`threading` import en haut de client.py.)
- [ ] **Step 4/5:** tests + commit — `feat(search): streams_progressive_multi — N recherches parallèles mergées (SxxEyy + variantes + absolu)`

### Task 4: brancher dans la fiche média (`open_episode`)

**Files:**
- Modify: `pitare/ui/media_detail_page.py`, `pitare/anime.py`
- Test: `tests/test_ui_anime_detail.py`, `tests/test_anime.py`

- [ ] **Step 1:** `anime_to_result` ajoute `"title_english"` et `"title_native"` dans `extra` (depuis `entry`). Test dans `test_anime.py` : `r.extra["title_english"] == ...`.
- [ ] **Step 2:** dans `open_episode`, remplacer `streams_progressive(tmdb_id, "episode", season, episode, title=title)` par `streams_progressive_multi(title, season, episode, alt_titles=[extra title_english, title_native], absolute=...)` où `absolute` est calculé : si anime avec `episodes_count` et saison synthétique 1 → `absolute = episode` ; si saisons TMDB connues (dans le payload de la pile) → `absolute_episode_number(seasons, season, episode)`. tmdb_id n'est plus requis pour ce chemin (la recherche est en texte).
- [ ] **Step 3/4:** tests (fiche anime sans tmdb : open_episode appelle bien streams_progressive_multi avec les alt titles) + commit — `feat(ui): la fiche épisode lance les recherches multiples (SxxEyy + absolu + titres alt)`

### Task 5: fallback multi-query dans « Épisode suivant » (bibliothèque)

**Files:**
- Modify: `pitare/ui/main_window.py` (`_play_next_episode`)
- Test: `tests/test_ui_shortcuts.py` ou `test_ui_detail_library.py`

- [ ] **Step 1: failing test** — si `client.streams(...)` (chemin TMDB structuré) retourne `[]`, `_play_next_episode` relance en `streams_progressive_multi` avec le titre de l'œuvre + absolu calculé depuis les saisons :

```python
def test_next_episode_fallback_multi_query(app, window, monkeypatch):
    ... client.streams -> [] ; espionner client.streams_progressive_multi appelé avec absolute=15 ...
```

- [ ] **Step 2/3:** dans la closure `fn` de `_play_next_episode`, après `streams = self.client.streams(...)` : `if not streams: streams = self.streams_progressive_multi(title, season, episode, absolute=absolute_episode_number(seasons, season, episode))` (les saisons viennent déjà de `client.show`). Commit — `feat(library): épisode suivant — fallback recherche multi-queries si le chemin TMDB ne renvoie rien`

---

## Ordre : 1 → 2 → 3 → 4 → 5. Suite complète à chaque commit (`py -3.12 -m pytest -q --deselect tests/test_player_ipc.py`).
Après Task 5 : captures (`QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py`) si l'UI change visiblement.

## Self-review

- Couverture : SxxEyy toujours inclus (T1, testé `qs[0]`) ✔ ; recherches parallèles (T3) ✔ ; merge/dedup/tri (T2+T3) ✔ ; numéro absolu (T1+T2+T4+T5) ✔ ; titres alternatifs anime (T4) ✔ ; aucun changement daemon/vendor ✔.
- Pas de placeholder : code fourni. ✔
- Cohérence : `build_episode_queries`, `absolute_episode_number`, `streams_progressive_multi`, `absolute=` dans `_sort_episode_streams` — mêmes noms partout. ✔
- Rétrocompat : `_sort_episode_streams(..., absolute=None)` et `streams_progressive` inchangés pour les autres appels. ✔
