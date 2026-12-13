# Design — Pertinence de la recherche de torrents depuis les fiches (2026-12-13)

> Spec validée avec l'utilisateur le 2026-12-13 (3 options proposées, reco retenue :
> « Multi-query + merge natif »).

## Contexte et faits mesurés (daemon patché local, 127.0.0.1:65220)

Ce qu'on cherche aujourd'hui selon les cas :

| Cas | Requête(s) | Preuve |
|---|---|---|
| Recherche directe (texte tapé) | 1 requête brute `search_torrents(query)` | — |
| Fiche **film** | 1 requête brute = titre localisé seul (`streams_progressive(tmdb_id,"movie",title=result.title)`) | `Operation Kabul` → **0 résultat** raw ; `/api/movies/1481600/streams` (imdb) → **10 résultats pertinents** |
| Fiche **épisode** série/anime | multi-query `build_episode_queries` (SxxEyy, S1E2, absolu, titres alternatifs) | TLOU S01E01 : raw → 10 exacts, natif → 19 (packs saison) |
| Lecture auto épisode suivant | natif `/api/shows/{id}/s/e/streams` puis fallback multi-query | `main_window._play_next_episode` |

Cas utilisateur « Opération Kaboul » : TMDB FR = `Opération Apagan, exfiltrer Kaboul` (2024,
id 1390416) et `Operation Kabul` (2025, id 1481600, original `Sárkányok Kabul felett`).
La fiche envoie le titre localisé brut → 0 résultat chez les providers qui répondent
(knaben/yts ; torrentio 404 en recherche texte ; 1337x/bt4g/TPB injoignables en IPv6 sur
la machine de dev). La route native par imdb trouve le film. Root cause : **les films
n'ont ni multi-query ni route native**, contrairement aux épisodes.

## Objectif

Depuis la fiche d'un film, d'une série (épisode) ou d'un animé, remonter **toujours des
résultats pertinents** : requêtes multiples pertinentes + fusion avec la recherche native
du daemon (imdb), tri de pertinence renforcé.

## Design retenu

### 1. `build_movie_queries(title, year, alt_titles)` (nouveau, dans `episode_queries.py` renommé ou nouveau module `search_queries.py`)

Ordre (dédupliqué, conservant l'ordre) :
1. `Titre 2024` (titre localisé + année — ce que les trackers indexent le plus)
2. `Titre` (titre seul, repli large)
3. pour chaque titre alternatif (original/anglais/natif, via `alt_titles_for`) :
   `Alt 2024`, puis `Alt`
4. variante ascii-fold du titre principal + année (`Opération Apagan…` → `Operation Apagan… 2024`) si différente

Pas de variantes « FRENCH »/« MULTi »/qualité (YAGNI — les trackers matchent en sous-chaîne).

### 2. Fiche film : multi-query + merge natif

- `ElementumClient.streams_progressive_multi` généralisée (ou nouvelle `search_movies_progressive`) :
  lance en parallèle les `build_movie_queries(...)` via `search_torrents` (partiels NDJSON) **ET**
  `streams(tmdb_id, "movie")` (route native, ~30 s mais imdb), fusionne avec `dedup_streams`,
  émet au fur et à mesure via `streams_cb`, tri final `_sort_movie_streams` amélioré.
- `media_detail_page` : pour un film, passer `alt_titles` depuis la fiche détail
  (`client.movie(tmdb_id)` → `original_title`, + `lang=en` comme `_fetch_show_details` pour les séries)
  et l'année (`year`/`release_date` de l'extra).

### 3. `_sort_movie_streams(results, title, alt_titles=(), year=None)` amélioré

Score = max(`_title_score(t, r.title)`) sur le titre principal + chaque titre alternatif,
normalisé ascii (dé-accentué) des deux côtés pour que « opération » matche « operation ».
Bonus si l'année du film apparaît dans le nom du torrent. Tri : score desc, puis seeders.
Le bruit (score 0) reste en bas, jamais supprimé (mieux vaut du bruit que rien).

### 4. Épisodes / animés : inchangé côté requêtes (déjà multi-query), mais le fallback
natif `client.streams(tmdb_id,"episode",...)` reste (déjà en place dans `main_window`).

## Hors scope

- Modifier le daemon (patches) — on reste côté client Pitare.
- Recherche directe texte : inchangée (l'utilisateur tape ce qu'il veut).
- Providers FR (cpasbien…) : hors scope, dépend de la config utilisateur.

## Tests

- `tests/test_episode_queries.py` (ou nouveau `test_search_queries.py`) :
  `build_movie_queries` (ordre, dédup, année, alt titres, ascii-fold), `_title_score`
  insensible aux accents, `_sort_movie_streams` avec alt_titles + année.
- Test client avec daemon stub : `streams_progressive_multi` movie émet des partiels et
  fusionne natif + raw sans doublons.
- Repro live (daemon local) : `Operation Kabul` → résultats > 0 depuis la fiche.
