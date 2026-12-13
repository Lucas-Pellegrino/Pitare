# Pertinence recherche torrents depuis les fiches — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Depuis la fiche d'un film (cas « Opération Kaboul » : 0 résultat en raw contre 10 via la route imdb), remonter toujours des résultats pertinents : multi-query films (titre+année, titres alternatifs, variante ascii) + merge avec la route native `/api/movies/{id}/streams`, tri de pertinence renforcé (accents-insensible, bonus année).

**Architecture:** Nouveau module `pitare/search_queries.py` (`fold_ascii`, `build_movie_queries`) à côté de `episode_queries.py`. Côté client (`daemon/client.py`) : `_title_score` replié ascii-insensible, `_sort_movie_streams(results, title, alt_titles=(), year=None)` multi-titres + bonus année, et `search_movies_progressive(tmdb_id, title, year, extra, ...)` qui lance en threads les queries + la route native `streams(tmdb_id,"movie")` et fusionne (dedup + tri) avec émission progressive. `media_detail_page` branche film appelle `search_movies_progressive`. Les épisodes gardent leur multi-query existant.

**Tech Stack:** Python 3.12, PySide6 (UI inchangée ici hormis le detail page), requests, pytest. Daemon patché local pour vérif live (`build/bin/elementum.exe`, port 65220).

---

## Task 1: `pitare/search_queries.py` — fold_ascii + build_movie_queries + tests

**Files:**
- Create: `pitare/search_queries.py`
- Create: `tests/test_search_queries.py`

- [ ] **Step 1: Write the failing tests**

`tests/test_search_queries.py`:

```python
"""Tests de construction des queries de recherche de FILMS (titre + année + alternatifs + ascii)."""

from pitare.search_queries import build_movie_queries, fold_ascii


def test_fold_ascii_strips_accents():
    assert fold_ascii("Opération Apagan, exfiltrer Kaboul!") == "operation apagan exfiltrer kaboul"
    assert fold_ascii("Sárkányok Kabul felett") == "sarkanyok kabul felett"
    assert fold_ascii("Dune: Part Two") == "dune part two"


def test_year_first_then_bare_title():
    qs = build_movie_queries("Dune", 2021)
    assert qs[0] == "Dune 2021"
    assert "Dune" in qs


def test_alt_titles_with_year_then_bare():
    qs = build_movie_queries("Opération Apagan, exfiltrer Kaboul", 2024,
                             alt_titles=["Operation Apagan"])
    assert qs[0] == "Opération Apagan, exfiltrer Kaboul 2024"
    assert "Operation Apagan 2024" in qs
    assert "Operation Apagan" in qs


def test_ascii_variant_of_primary_added_when_different():
    qs = build_movie_queries("Opération Kaboul", 2024)
    assert "Operation Kaboul 2024" in qs  # variante sans accents du titre principal
    assert qs[0] == "Opération Kaboul 2024"  # le titre original reste en premier


def test_no_duplicates_and_primary_excluded_from_alt():
    qs = build_movie_queries("Dune", 2021, alt_titles=["Dune", "Dune: Part Two"])
    assert len(qs) == len(set(qs))
    assert qs.count("Dune 2021") == 1
    assert "Dune: Part Two 2021" in qs


def test_no_year_no_year_queries():
    qs = build_movie_queries("Dune", None, alt_titles=["Dune EN"])
    assert all(" 20" not in q for q in qs)
    assert qs[0] == "Dune"
    assert "Dune EN" in qs
```

- [ ] **Step 2: Run to verify RED**

Run (background chunké, log `C:\Users\hz230\.vibe\tmp\`): `py -3.12 -m pytest tests/test_search_queries.py -x -q`
Expected: FAIL (ModuleNotFoundError).

- [ ] **Step 3: Implement `pitare/search_queries.py`**

```python
"""Construction des requêtes de recherche torrents pour un FILM.

Ordre : titre principal + année d'abord (ce que les trackers indexent le plus),
puis le titre seul, puis la variante ascii (sans accents) du titre principal,
puis chaque titre alternatif (original/anglais/natif) avec puis sans année.
Les trackers indexent le titre original/anglais et sans accents, pas le
titre localisé accentué.
"""

from __future__ import annotations

import re
import unicodedata


def fold_ascii(text: str) -> str:
    """Repli ascii + normalisation : minuscules, accents supprimés (NFKD), ponctuation -> espace."""
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text)
    no_accents = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", no_accents.lower()).strip()


def build_movie_queries(title: str, year: int | str | None = None,
                        alt_titles: list[str] | None = None) -> list[str]:
    """Queries ordonnées pour un film : 'Titre 2024', 'Titre', la variante ascii du
    titre principal ('Operation Kabul 2024'), puis pour chaque titre alternatif
    'Alt 2024' / 'Alt'. Dédupliquées, ordre conservé."""
    primary = (title or "").strip()
    y = str(year).strip()[:4] if year else ""
    queries: list[str] = []
    if primary:
        queries.append(f"{primary} {y}" if y else primary)
        if y:
            queries.append(primary)  # titre seul en repli
        folded = fold_ascii(primary)
        if folded and folded != primary.lower():
            # variante sans accents, mots capitalisés : "Opération Kaboul" -> "Operation Kabul"
            folded_title = " ".join(w.capitalize() for w in folded.split())
            queries.append(f"{folded_title} {y}" if y else folded_title)
            if y:
                queries.append(folded_title)
    for t in (alt_titles or []):
        t = (t or "").strip()
        if not t or t == primary:
            continue
        queries.append(f"{t} {y}" if y else t)
        if y:
            queries.append(t)
    seen: set[str] = set()
    out: list[str] = []
    for q in queries:
        if q and q not in seen:
            seen.add(q)
            out.append(q)
    return out
```

- [ ] **Step 4: Run tests GREEN** (`pytest tests/test_search_queries.py -q` → all PASS, incl. `test_ascii_variant_of_primary_added_when_different`).
- [ ] **Step 5: Commit** `git commit -m "feat(search): build_movie_queries — titre+année, alternatifs, variante ascii"` (+ heredoc Mistral Vibe).

---

## Task 2: `daemon/client.py` — score ascii-insensible + `_sort_movie_streams` multi-titres + tests

**Files:**
- Modify: `pitare/daemon/client.py:116-131` (`_title_score`), `:257-262` (`_sort_movie_streams`)
- Modify: `tests/test_daemon_client.py` (ajouter tests)

- [ ] **Step 1: failing tests** — dans `tests/test_daemon_client.py`:

```python
def test_title_score_ignores_accents():
    from pitare.daemon.client import _title_score
    assert _title_score("Opération Kaboul", "Operation Kabul 2026 HDRip") == 1.0

def test_sort_movie_streams_alt_titles_and_year_bonus():
    from pitare.daemon.client import _sort_movie_streams, TorrentResult
    def r(title, seeds=0): return TorrentResult(title=title, uri="magnet:?xt=urn:btih:" + "0"*40, seeders=seeds)
    res = [r("Random junk 1080p", 999), r("Operation Kabul 2025 1080p", 10), r("Operation Kabul 1080p", 50)]
    out = _sort_movie_streams(res, "Opération Kaboul", alt_titles=["Operation Kabul"], year=2025)
    assert out[0].title.startswith("Operation Kabul 2025")  # même score, bonus année puis seeders
    assert out[-1].title.startswith("Random junk")
```

- [ ] **Step 2: run RED.**
- [ ] **Step 3: implement** — `_title_score` replie les deux côtés via `fold_ascii` (import depuis `..search_queries`) avant le test de tokens ; `_sort_movie_streams(results, title, alt_titles=(), year=None)` :

```python
def _sort_movie_streams(results: list, title: str, alt_titles: list | None = None, year: int | str | None = None) -> list:
    """Tri de pertinence film : score = max du score de titre sur le titre principal
    et chaque titre alternatif (accents-insensible), + bonus si l'année du film est
    dans le nom du torrent. Bruit (score 0) en bas, jamais supprimé."""
    titles = [title] + [t for t in (alt_titles or []) if t and t != title]
    y = str(year)[:4] if year else ""

    def _score(r) -> float:
        s = max((_title_score(t, r.title) for t in titles), default=0.0)
        if y and re.search(rf"\b{re.escape(y)}\b", r.title or ""):
            s += 0.25
        return s

    return sorted(results, key=lambda r: (-_score(r), -(r.seeders or 0)))
```

- [ ] **Step 4: run GREEN** (tous les tests client, chunkés).
- [ ] **Step 5: commit.**

---

## Task 3: `daemon/client.py` — `search_movies_progressive` (multi-query + route native, merge progressif)

**Files:**
- Modify: `pitare/daemon/client.py` (nouvelle méthode après `streams_progressive_multi`, ~ligne 798)
- Modify: `tests/test_daemon_client.py` (fake client : search_torrents + streams stubés, vérifier fusion/dédup/émission)

- [ ] **Step 1: failing test** — fake client avec `search_torrents(query)` qui retourne selon la query, et `streams(tmdb_id, "movie")` qui retourne un doublon (même info_hash) + un unique ; `search_movies_progressive` doit émettre via streams_cb des listes dédupliquées et triées, et retourner la liste finale fusionnée.
- [ ] **Step 2: run RED.**
- [ ] **Step 3: implement** (même pattern threads/lock/cancel que `streams_progressive_multi`) :

```python
def search_movies_progressive(self, tmdb_id: int, title: str, year=None, extra: dict | None = None,
                              progress_cb=None, streams_cb=None, cancel_event=None) -> list[TorrentResult]:
    """Streams d'un film depuis la fiche : multi-query raw (build_movie_queries :
    titre+année, alternatifs, ascii) EN PARALLÈLE de la route native
    /api/movies/{id}/streams (Burst par imdb), fusion dedup + tri pertinence,
    émis au fur et à mesure via streams_cb."""
    from ..search_queries import build_movie_queries
    from ..episode_queries import alt_titles_for

    alt = list(alt_titles_for(title, extra or {}))
    if tmdb_id:
        try:
            detail = self.movie(tmdb_id)
            alt += alt_titles_for(title, detail)
        except DaemonError:
            pass
        try:
            en = self.movie(tmdb_id, lang="en")
            if isinstance(en, dict):
                alt += alt_titles_for(title, {"title_english": en.get("title")})
        except DaemonError:
            pass
    queries = build_movie_queries(title, year, alt_titles=alt)
    ...  # même squelette que streams_progressive_multi : threads par query + 1 thread
         # pour self.streams(tmdb_id, "movie"), dedup_streams, _sort_movie_streams(...,
         # alt_titles=alt, year=year) à chaque émission
```

- [ ] **Step 4: run GREEN.**
- [ ] **Step 5: commit.**

---

## Task 4: `media_detail_page.py` — branche film appelle `search_movies_progressive`

**Files:**
- Modify: `pitare/ui/media_detail_page.py:378-388`

- [ ] **Step 1:** remplacer l'appel `self.client.streams_progressive(tmdb_id, "movie", title=result.title, ...)` par :

```python
lambda progress_cb=None, streams_cb=None: self.client.search_movies_progressive(
    tmdb_id, result.title,
    year=(result.extra or {}).get("year") or (result.extra or {}).get("release_date"),
    extra=result.extra if isinstance(result.extra, dict) else None,
    progress_cb=progress_cb, streams_cb=streams_cb, cancel_event=self._cancel_event,
),
```

- [ ] **Step 2:** `streams_progressive` reste pour compatibilité (tests / fallback) — ne pas la supprimer.
- [ ] **Step 3:** lancer les tests UI chunkés (test_ui_detail*, test_ui_tabs) → PASS.
- [ ] **Step 4:** commit.

---

## Task 5: Vérification live contre le daemon local (preuve du cas Opération Kaboul)

- [ ] Démarrer le daemon patché local (voir AGENTS.md §19, work dir `C:\Users\hz230\.vibe\tmp\repro-daemon`).
- [ ] Script de vérif : appeler `search_movies_progressive(1481600, "Operation Kabul", year=2025)` → attendre résultat final, printer count + top 3. **Attendu : count > 0 et top = « Operation Kabul … »** (avant fix : 0 en raw seul).
- [ ] Même vérif pour l'épisode (TLOU S01E01) pour non-régression : `streams_progressive_multi` inchangé → toujours ~10+ résultats.
- [ ] Arrêter le daemon (kill par PID).
- [ ] Commit (si ajustements) + push.

---

## Self-review (fait à la rédaction)

- Spec coverage : multi-query films ✓ (Task 1), merge natif ✓ (Task 3), tri renforcé ✓ (Task 2), fiche film branchée ✓ (Task 4), épisodes/animes non régressés ✓ (Task 5), preuve live ✓ (Task 5).
- Pas de placeholder laissé volontairement sauf flaggé dans Task 1 (variante ascii à compléter).
- `streams_progressive` conservée : pas de casse des tests existants.
