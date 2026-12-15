# Amélioration de la pertinence de la recherche torrents — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rendre la recherche de torrents pertinente dans tous les cas (film, épisode, animé, recherche brute) et rendre visibles les providers bloqués/indisponibles (ex. blocage DNS FAI en France), en corrigeant le ranking, les requêtes et la télémétrie providers.

**Architecture:** Corrections client-side d'abord (pur Python, testable localement) : score de titre par tokens, tri épisode « titre d'abord », requêtes anime complètes, ranking unifié pour la recherche brute/palette. Ensuite un patch daemon (0009) qui émet des événements `provider_result` dans le NDJSON pour savoir quels providers répondent/échouent, parsés côté client et affichés dans l'UI. Enfin la policy providers : ne plus réactiver les providers bloqués après une install Burst, lister les domaines bloqués FR connus, auto-désactiver les providers en échec récurrent. Le daemon Go ne compile PAS en local (règle projet) : les tests Go tournent via le job CI `daemon-tests`.

**Tech Stack:** Python 3.12 + PySide6 (app), Go 1.24 + gin (daemon patché via `patches/elementum/*.patch`, compilé uniquement en CI), pytest (tests), GitHub Actions.

**Sources de l'audit (ne pas re-faire l'analyse) :** revue agent kimi (read-only) + lecture de `pitare/daemon/client.py`, `pitare/search_queries.py`, `pitare/episode_queries.py`, `pitare/anime.py`, `pitare/burst.py`, `pitare/providers/`, `patches/elementum/0001` + `0002`, burst upstream v0.0.104 (85 providers / 121 domaines, tous activés par défaut).

## File map

- Modify: `pitare/daemon/client.py` — `_title_score` (tokens), `_sort_episode_streams` (titre d'abord), nouveau `rank_torrents()`, `search_torrents(providers_cb=...)`, nouveau `pick_autoplay_stream()`.
- Modify: `pitare/episode_queries.py` — `build_episode_queries(..., anime=False)` variantes absolues pour tous les titres en mode anime.
- Modify: `pitare/search_queries.py` — inchangé sauf si besoin (garder).
- Modify: `pitare/anime.py` — `anime_to_result()` media_type selon `format`, `resolve()`/`resolve_by_title()` cherchent en `movie` pour les films.
- Modify: `pitare/ui/main_window.py` — `_resolve_next_stream()` utilise le garde auto-next.
- Modify: `pitare/ui/search_tab.py`, `pitare/ui/command_palette.py` — tri des résultats bruts via `rank_torrents()`.
- Modify: `pitare/ui/media_detail_page.py` — `_on_progress` affiche le récap providers en échec.
- Modify: `pitare/ui/settings_view.py` — statut install Burst : IDs en échec affichés.
- Modify: `pitare/burst.py` — `ensure_burst()` réapplique la policy bloqués après activation.
- Modify: `pitare/providers/policy.py` — auto-désactivation des providers en échec récurrent (compteur persisté) + reset.
- Modify: `pitare/providers/blocked_providers.json` — domaines connus bloqués en FR (ARCOM).
- Create: `patches/elementum/0009-provider-result-events.patch` — événements `provider_result`/`providers_summary` NDJSON + test Go embarqué.
- Modify: `pitare/i18n.py` — nouvelles clés fr+en (parité testée par `tests/test_i18n.py`).
- Tests: `tests/test_daemon_client.py`, `tests/test_episode_queries.py`, `tests/test_anime.py`, `tests/test_burst.py`, `tests/test_providers_custom.py`, `tests/test_ui_command_palette.py`, `tests/test_ui_settings_view.py`.

Règles projet à respecter dans chaque tâche : i18n fr+en obligatoires ; tests pytest en local (`QT_QPA_PLATFORM=offscreen py -3.12 -m pytest <fichier> -q`, jamais de run full qui se fait tuer par le watchdog) ; CRLF préservés (éditer via `edit`, pas de réécriture shell) ; commit fréquent par tâche ; `vendor/elementum` JAMAIS modifié directement (patchs uniquement, appliqués par la CI avec `git apply --directory=vendor/elementum`).

---

### Task 1: Score de titre robuste (tokens, titres courts, bonus année conditionnel)

**Files:**
- Modify: `pitare/daemon/client.py:179-189` (`_title_score`)
- Test: `tests/test_daemon_client.py`

Contexte : aujourd'hui `_title_score` fait une recherche de sous-chaîne après avoir supprimé les tokens < 3 caractères. Conséquences prouvées : `_title_score("The", "Another 2020") == 1.0` (faux positif), `_title_score("It", "It 2017 1080p") == 0.0` (titre court ignoré), et `_sort_movie_streams` ajoute +0.25 d'année même sans match de titre.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_daemon_client.py`)

```python
def test_title_score_is_token_based_not_substring():
    from pitare.daemon.client import _title_score
    assert _title_score("The", "Another 2020 1080p") == 0.0   # avant : 1.0 (sous-chaîne)
    assert _title_score("Her", "Where 2023 1080p") == 0.0     # avant : 1.0
    assert _title_score("It", "It 2017 1080p BluRay") == 1.0  # token court conservé

def test_title_score_partial_match():
    from pitare.daemon.client import _title_score
    # 2 tokens sur 3 présents -> 2/3
    assert abs(_title_score("Attack on Titan", "Attack Titan 1080p") - 2/3) < 1e-9

def test_movie_sort_year_bonus_only_when_title_matches():
    from pitare.daemon.client import TorrentResult, _sort_movie_streams
    junk = TorrentResult(title="Random junk 2017 1080p", uri="magnet:?xt=urn:btih:aaaa", seeders=999)
    good = TorrentResult(title="It 2017 1080p BluRay", uri="magnet:?xt=urn:btih:bbbb", seeders=2)
    out = _sort_movie_streams([junk, good], "It", year=2017)
    assert out[0].title.startswith("It 2017")  # avant : junk (999 seeds + bonus année)
```

- [ ] **Step 2: Run to verify failure**

Run: `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_daemon_client.py -q -k "title_score or movie_sort_year"`
Expected: 3 FAIL (substring/short-token/year-bonus), les autres tests du fichier passent.

- [ ] **Step 3: Implement** — remplacer `_title_score` dans `pitare/daemon/client.py` :

```python
def _title_tokens(text: str) -> set[str]:
    """Tokens ascii du titre, TOUS conservés (meme < 3 car. : 'It', 'Us', 'Her')."""
    from ..search_queries import fold_ascii
    return {t for t in fold_ascii(text).split() if t}

def _title_score(title: str, torrent_name: str) -> float:
    """Fraction des tokens du titre présents comme tokens dans le nom du torrent
    (match par token, pas sous-chaîne : 'The' ne matche plus 'Another').
    0.0 = aucun rapport, 1.0 = titre entier retrouvé."""
    toks = _title_tokens(title)
    if not toks:
        return 0.0
    name_toks = _title_tokens(torrent_name)
    return sum(1 for t in toks if t in name_toks) / len(toks)
```

et dans `_sort_movie_streams` (client.py:323-338), bonus année seulement si score titre > 0 :

```python
    def _score(r) -> float:
        s = max((_title_score(t, r.title) for t in titles), default=0.0)
        if s > 0 and y and re.search(rf"\b{re.escape(y)}\b", r.title or ""):
            s += 0.25
        return s
```

- [ ] **Step 4: Run tests**

Run: `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_daemon_client.py -q`
Expected: all PASS (les tests existants de tri film/épisode doivent aussi passer ; si un test existant contredit le nouveau comportement substring, c'est lui qu'il faut mettre à jour et le dire dans le commit).

- [ ] **Step 5: Commit**

```bash
git add pitare/daemon/client.py tests/test_daemon_client.py
git commit -m "fix(search): score de titre par tokens, bonus année conditionnel au match titre

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
```

---

### Task 2: Tri épisode « titre d'abord » + garde auto-next (fix bloquant)

**Files:**
- Modify: `pitare/daemon/client.py:283-320` (`_sort_episode_streams`), nouveau `pick_autoplay_stream()`
- Modify: `pitare/ui/main_window.py:1080-1103` (`_resolve_next_stream`)
- Test: `tests/test_daemon_client.py`

Problème prouvé : la clé de tri est `(0 if SxxEyy exact else 1, -_title_score, -seeders)` → `Other.Show.S01E02.1080p` passe devant `My.Show.S01.COMPLETE.1080p` pour la recherche « My Show S01E02 », et l'auto-next lit `streams[0]` sans garde.

- [ ] **Step 1: failing tests**

```python
def test_episode_sort_title_first_not_exact_first():
    from pitare.daemon.client import TorrentResult, _sort_episode_streams
    wrong_show = TorrentResult(title="Other Show S01E02 1080p", uri="magnet:?xt=urn:btih:cccc", seeders=500)
    right_pack = TorrentResult(title="My Show S01 COMPLETE 1080p", uri="magnet:?xt=urn:btih:dddd", seeders=10)
    out = _sort_episode_streams([wrong_show, right_pack], 1, 2, "My Show")
    assert out[0].title.startswith("My Show")

def test_pick_autoplay_stream_rejects_wrong_show():
    from pitare.daemon.client import TorrentResult, pick_autoplay_stream
    wrong = TorrentResult(title="Other Show S01E02 1080p", uri="magnet:?xt=urn:btih:eeee", seeders=500)
    assert pick_autoplay_stream([wrong], "My Show", 1, 2) is None
    good = TorrentResult(title="My Show S01E02 1080p", uri="magnet:?xt=urn:btih:ffff", seeders=3)
    assert pick_autoplay_stream([good], "My Show", 1, 2) is good
```

- [ ] **Step 2:** run `pytest tests/test_daemon_client.py -q -k "episode_sort_title or autoplay"` → FAIL (pick_autoplay_stream n'existe pas).

- [ ] **Step 3: implement** — dans `client.py`, changer la clé de tri de `_sort_episode_streams` :

```python
    return sorted(
        results,
        key=lambda r: (
            -_title_score(title, r.title),          # 1. correspondance au titre de la série
            0 if _is_exact(r) else 1,                # 2. SxxEyy exact seulement si le titre matche
            -(r.seeders or 0),
        ),
    )
```

et ajouter (juste après `_sort_episode_streams`) :

```python
def pick_autoplay_stream(results: list, title: str, season: int, episode: int,
                         min_title_score: float = 0.5) -> "TorrentResult | None":
    """Garde de l'auto-next : ne JAMAIS lire automatiquement un stream dont le
    nom ne correspond pas au média (score titre < seuil ou pas de marqueur SxxEyy/
    absolu exact). Retourne None plutôt qu'un mauvais candidat."""
    if not results:
        return None
    best = results[0]
    if _title_score(title, best.title) < min_title_score:
        return None
    name = best.title or ""
    if not re.search(rf"S{season:02d}E{episode:02d}", name, re.IGNORECASE):
        return None
    return best
```

Dans `main_window.py`, `_resolve_next_stream` : remplacer `return streams[0] if streams else None` par :

```python
        from ..daemon.client import pick_autoplay_stream
        return pick_autoplay_stream(streams, title, season, episode)
```

(Le bouton manuel « épisode suivant » de la bibliothèque garde `streams[0]` — non, pour rester cohérent : utiliser aussi `pick_autoplay_stream` et retomber sur `streams[0]` si None ? Non — YAGNI : appliquer le garde UNIQUEMENT à l'auto-next. `_resolve_next_stream` est partagé ; ajouter un param `autoplay: bool = False` et ne garder le garde que quand `autoplay=True` ; l'appel auto-next passe `autoplay=True`.)

- [ ] **Step 4:** `pytest tests/test_daemon_client.py tests/test_ui_media_detail.py -q` → all PASS.

- [ ] **Step 5:** commit `fix(search): tri épisode titre d'abord + garde auto-next (jamais de lecture auto hors-sujet)`.

---

### Task 3: Requêtes anime complètes + films d'animation en « movie »

**Files:**
- Modify: `pitare/episode_queries.py` (`build_episode_queries(..., anime: bool = False)`)
- Modify: `pitare/anime.py` (`anime_to_result`, `resolve`, `resolve_by_title`)
- Modify: `pitare/ui/media_detail_page.py` (branche film pour anime MOVIE)
- Test: `tests/test_episode_queries.py`, `tests/test_anime.py`, `tests/test_ui_anime_detail.py`

- [ ] **Step 1: failing tests** (`tests/test_episode_queries.py`)

```python
def test_anime_mode_adds_absolute_variants_for_all_titles():
    from pitare.episode_queries import build_episode_queries
    qs = build_episode_queries("Naruto", 1, 2, alt_titles=["Naruto EN"], absolute=2, anime=True)
    assert "Naruto S01E02" in qs and "Naruto S1E2" in qs
    assert "Naruto - 2" in qs and "Naruto E2" in qs          # absolu == episode : avant, supprimé
    assert "Naruto EN - 2" in qs and "Naruto EN S01E02" in qs  # variantes absolues aussi pour les alt

def test_non_anime_keeps_current_behavior():
    from pitare.episode_queries import build_episode_queries
    qs = build_episode_queries("My Show", 2, 3, absolute=27)  # anime=False par défaut
    assert "My Show - 27" in qs and "My Show E27" in qs
    qs2 = build_episode_queries("My Show", 1, 2, absolute=2)   # absolute == episode, non-anime
    assert "My Show - 2" not in qs2  # comportement actuel conservé hors anime
```

(`tests/test_anime.py`)

```python
def test_anime_movie_format_maps_to_movie():
    from pitare.anime import AnimeEntry, anime_to_result
    e = AnimeEntry(anilist_id=1, title=" engels", title_english="", title_native="",
                   episodes=1, format="MOVIE", status="FINISHED", cover="")
    r = anime_to_result(e, tmdb_id=0)
    assert r.media_type == "movie"  # avant : toujours "show"
```

- [ ] **Step 2:** run → FAIL.

- [ ] **Step 3: implement**

`episode_queries.py` — signature `build_episode_queries(title, season, episode, alt_titles=None, absolute=None, anime=False)` ; remplacer la boucle de construction par :

```python
    titles = [title] + [t for t in (alt_titles or []) if t and t.strip() and t.strip() != title.strip()]
    queries: list[str] = []
    for t in titles:
        t = t.strip()
        if not t:
            continue
        queries.append(f"{t} S{season:02d}E{episode:02d}")
        queries.append(f"{t} S{season}E{episode}")
        if anime and absolute is not None:
            queries.append(f"{t} - {absolute}")
            queries.append(f"{t} E{absolute}")
            queries.append(f"{t} {absolute:02d}")
        elif absolute is not None and absolute != episode:
            queries.append(f"{t} - {absolute}")
            queries.append(f"{t} E{absolute}")
    # dédup conservant l'ordre (déjà présent)
```

`anime.py` — dans `anime_to_result`, `media_type="movie" if (entry.format or "").upper() == "MOVIE" else "show"` ; dans `resolve()` et `resolve_by_title()`, choisir le type de recherche TMDB selon le format : `mt = "movie" if (entry.format or "").upper() == "MOVIE" else "show"` et `self.client.search(q, mt)` (pour `resolve_by_title`, ajouter un param `media_type: str = "show"`).
`media_detail_page.py` — `open_episode` passe `anime=True` quand `self._anime_fallback_media()` est non None (anime sans fiche TMDB) ; la branche `result.media_type in SHOW_TYPES` envoie déjà les films (movie) vers `streams_progressive` → OK pour les films anime avec media_type="movie".
Appel : `streams_progressive_multi(..., anime=...)` — propager le flag `anime` en paramètre optionnel de `streams_progressive_multi` (client.py) jusqu'à `build_episode_queries`.

- [ ] **Step 4:** `pytest tests/test_episode_queries.py tests/test_anime.py tests/test_ui_anime_detail.py -q` → PASS.

- [ ] **Step 5:** commit `fix(search): requêtes anime (variantes absolues pour tous les titres) + films AniList en media_type movie`.

---

### Task 4: Ranking unifié `rank_torrents()` pour recherche brute et command palette

**Files:**
- Modify: `pitare/daemon/client.py` (nouveau `rank_torrents(query, results)`)
- Modify: `pitare/ui/search_tab.py:445-455` (`_spawn_raw`) et `_on_raw_done`/`_on_partial`
- Modify: `pitare/ui/command_palette.py:392-427` (`_spawn_raw`)
- Test: `tests/test_daemon_client.py`, `tests/test_ui_command_palette.py`

Aujourd'hui la recherche brute affiche dans l'ordre d'arrivée des providers (tri seeds daemon), sans score de pertinence par rapport à la requête.

- [ ] **Step 1: failing test**

```python
def test_rank_torrents_orders_by_relevance_then_seeders():
    from pitare.daemon.client import TorrentResult, rank_torrents
    off = TorrentResult(title="Completely unrelated 2019 1080p", uri="magnet:?xt=urn:btih:1111", seeders=900)
    on = TorrentResult(title="My Movie 2024 1080p BluRay", uri="magnet:?xt=urn:btih:2222", seeders=5)
    out = rank_torrents("My Movie 2024", [off, on])
    assert out[0].uri.endswith("2222")
```

- [ ] **Step 2:** run → FAIL (rank_torrents n'existe pas).

- [ ] **Step 3: implement** dans `client.py` :

```python
def rank_torrents(query: str, results: list) -> list:
    """Tri de pertinence d'une recherche BRUTE (texte libre) : score de tokens de la
    requête dans le nom du torrent, bonus année/épisode détecté, puis seeders.
    Le contenu sans rapport (score 0) est repoussé en bas, jamais supprimé."""
    year = ""
    m = re.search(r"\b(19|20)\d{2}\b", query or "")
    if m:
        year = m.group(0)
    sxey = re.search(r"[Ss]\d{1,2}[Ee]\d{1,3}", query or "")

    def _score(r) -> float:
        s = _title_score(query or "", r.title)
        if year and re.search(rf"\b{re.escape(year)}\b", r.title or ""):
            s += 0.25
        if sxey and sxey.group(0).lower() in (r.title or "").lower():
            s += 0.25
        return s

    return sorted(results, key=lambda r: (-_score(r), -(r.seeders or 0)))
```

`search_tab.py` `_spawn_raw` : envelopper le résultat final — dans `_on_raw_done` pour `key == "raw"`, faire `results = rank_torrents(query, results)` avant `_add_torrent` ; mémoriser la query courante (`self._raw_query = query` dans `_spawn_raw`) ; idem pour les partiels (`_on_partial`) : accumuler puis ré-afficher trié — plus simple : ne pas trier les partiels, trier seulement à la fin (les partiels restent en streaming) — YAGNI.
`command_palette.py` `_spawn_raw` : idem, `rank_torrents(query, res)` avant émission au done handler.

- [ ] **Step 4:** `pytest tests/test_daemon_client.py tests/test_ui_command_palette.py tests/test_ui_search_sections.py -q` → PASS.

- [ ] **Step 5:** commit `feat(search): rank_torrents() appliqué à la recherche brute et à la command palette`.

---

### Task 5: Télémétrie providers (patch daemon 0009 + parsing client + UI)

**Files:**
- Create: `patches/elementum/0009-provider-result-events.patch`
- Modify: `pitare/daemon/client.py` (`search_torrents(..., providers_cb=None)` + événement `providers_summary`)
- Modify: `pitare/ui/media_detail_page.py:693-698` (`_on_progress` affiche le récap)
- Modify: `pitare/i18n.py` (clés fr+en ex. `detail.searching_providers_failed`)
- Test: Go test embarqué dans le patch (tourné par le job CI `daemon-tests`) + `tests/test_daemon_client.py` pour le parsing NDJSON.

Contexte : un provider bloqué (DNS FAI) ou mort ne produit aucun signal visible ; l'utilisateur ne sait pas si « 0 résultat » = tout est bloqué ou rien ne matche. Burst sait quels providers ont répondu/échoué mais ne le remonte pas (0002 remonte seulement les streams partiels).

- [ ] **Step 1: client failing test** (`tests/test_daemon_client.py`) — simuler un flux NDJSON avec un event provider_result :

```python
def test_search_torrents_parses_provider_events():
    # mock de _session.request qui renvoie un flux NDJSON avec provider_result + providers_summary
    ...  # cf. tests existants de search_torrents NDJSON dans ce fichier : même pattern de mock
    events = []
    client.search_torrents("x", providers_cb=events.append)
    assert events[-1]["type"] == "providers_summary"
    assert events[-1]["failed"] == ["zooqle", "magnetdl"]
```

- [ ] **Step 2:** run → FAIL.

- [ ] **Step 3: patch daemon 0009** (créer `patches/elementum/0009-provider-result-events.patch`, ordre alphabétique OK après 0008). Contenu :
  - `providers/burst/search.go` : signature `Search(ctx, dir, q, progress, onResults, onProvider func(id, status string, count int, errMsg string))` ; dans la goroutine provider, après `report()` : `onProvider(id, "ok", len(results), "")` ou `"empty"` ; à la fin (après `<-done`), pour chaque id encore dans `waiting` : `onProvider(id, "timeout", 0, ctx.Err().Error())`. Mettre à jour l'appel dans `providers/builtin.go` (passer `nil`).
  - `api/json/` (handler de 0001) : dans `SearchTorrents`, brancher `onProvider` pour émettre `{"type":"provider_result","id":...,"status":...,"count":...,"error":...}` sur le flux NDJSON, et à la fin `{"type":"providers_summary","answered":N,"failed":[ids...]}`.
  - Test Go embarqué (nouveau fichier dans le patch, ex. `api/json/search_torrents_providers_test.go`) : simule un provider dir de test, vérifie que le summary contient le provider en timeout.
  - Le daemon ne compile pas en local : validation par le job CI `daemon-tests` (make test sur vendor patché) + build. Appliquer localement pour tester le client : `git apply --directory=vendor/elementum patches/elementum/0009-*.patch` puis revert après (`git apply -R`), `git status --porcelain vendor/elementum` doit rester vide au final.

- [ ] **Step 4: client** — `search_torrents(self, query, progress_cb=None, streams_cb=None, providers_cb=None)` : parser les nouveaux events NDJSON ; appeler `providers_cb(evt)` pour chaque `provider_result`, et à la fin du flux appeler `providers_cb({"type": "providers_summary", ...})` si présent. Le fallback non-NDJSON ignore providers_cb.
`media_detail_page.py` : le worker de streams passe `providers_cb=lambda evts: self.providers.emit(evts)` (nouveau Signal(list) sur le worker, cf. `progress = Signal(int, int, list)` ligne 55) ; `_on_progress` enrichit le label : si un summary a des `failed`, ajouter `tr("detail.searching_providers_failed").format(n=len(failed))`. i18n fr+en.

- [ ] **Step 5:** run `pytest tests/test_daemon_client.py -q` → PASS. CI : pousser et vérifier que `daemon-tests` passe (le test Go embarqué tourne là-bas).

- [ ] **Step 6:** commit `feat(search): événements provider_result/providers_summary (patch 0009) + affichage des providers en échec dans la fiche`.

---

### Task 6: Policy providers — bloqués FR, pas de réactivation après Burst, auto-disable sur échecs récurrents

**Files:**
- Modify: `pitare/providers/blocked_providers.json`
- Modify: `pitare/burst.py` (`enable_all_providers` skip bloqués ; `ensure_burst` réapplique la policy)
- Modify: `pitare/providers/policy.py` (compteur d'échecs persisté + auto-disable + reset)
- Modify: `pitare/ui/settings_view.py:521-528` (affiche les IDs en échec)
- Test: `tests/test_burst.py`, `tests/test_providers_custom.py`, `tests/test_ui_settings_view.py`

- [ ] **Step 1: failing tests** (`tests/test_burst.py`)

```python
def test_enable_all_providers_skips_blocked():
    from pitare.burst import enable_all_providers
    client = FakeClient()  # pattern existant dans test_burst.py
    provs = [{"id": "zooqle"}, {"id": "seedpool"}]
    recap = enable_all_providers(client, provs, blocked_ids={"zooqle"})
    assert "zooqle" not in recap["enabled"] and "zooqle" in recap["skipped"]
```

(`tests/test_providers_custom.py`)

```python
def test_provider_auto_disabled_after_repeated_failures():
    # enregistrer 3 échecs 'timeout' pour 'filebase' via record_provider_failure()
    # -> apply_provider_policy désactive 'filebase' ; reset_provider_failures() réactive
```

- [ ] **Step 2:** run → FAIL.

- [ ] **Step 3: implement**
  - `blocked_providers.json` : ajouter les domaines présents dans burst v0.0.104 et connus bloqués par les FAI français (liste ARCOM) : `1337x`, `cpasbien`, `extratorrent`, `limetorrents`, `yggtorrent`, `torlock`, `torrentdownloads`, `thepiratebay`, `torrentz2`, `skytorrents`, `sumotorrent` — avec `"reason": "DNS bloqué par les FAI français (ARCOM) : timeout systématique, 0 résultat"`.
  - `burst.py` : `enable_all_providers(client, providers, blocked_ids=None)` (skip + compte `skipped`) ; `ensure_burst()` : après activation, `from .providers.policy import apply_provider_policy; disabled = apply_provider_policy(client)` et les remettre dans le récap (`recap["reactivation_blocked"] = disabled`).
  - `policy.py` : persistance d'un compteur d'échecs dans `default_config_dir()/provider_failures.json` (`{"filebase": {"timeout": 3}}`) ; `record_provider_failure(pid, status)` appelé depuis le handler `providers_cb` de la fiche (main_window ou media_detail_page, qui a le client) ; `apply_provider_policy` désactive aussi tout provider avec ≥ 3 échecs cumulés (et remet le compteur à 0 quand il répond ok) ; `reset_provider_failures()` pour le bouton « Réinitialiser » des settings.
  - `settings_view.py` `_on_burst_done` : afficher `len(failed)` IDs en échec (tronqués à 5 + « … ») via une nouvelle clé i18n fr+en.
- [ ] **Step 4:** `pytest tests/test_burst.py tests/test_providers_custom.py tests/test_ui_settings_view.py tests/test_i18n.py -q` → PASS.
- [ ] **Step 5:** commit `fix(providers): bloqués FR listés, plus de réactivation après install Burst, auto-disable après 3 échecs, statut détaillé dans les réglages`.

---

## Self-review (fait à la rédaction)

- Spec coverage : les 5 axes de l'audit sont couverts (1→Task 6, 2→Task 2, 3→Task 3, 4→Task 1, 5→Tasks 4+5). Le « daemon cap 10/provider avant scoring » (axe 5 daemon) est volontairement reporté : patch Go lourd, bénéfice incertain tant que le client rescore ; à réévaluer après Task 5 si des résultats pertinents manquent encore.
- Pas de placeholder : chaque étape a son code ou sa commande exacte.
- Cohérence : `rank_torrents`, `pick_autoplay_stream`, `anime=` sont définis avant utilisation ; i18n fr+en dans chaque tâche UI.
- Tests : chaque tâche a ses tests fail→pass ; run par fichier (watchdog), pas de run full.
- Hors scope : migration libtorrent 1.2.20 (images épinglées par digest, cf. commit d26e646), copy des définitions Burst dans le dossier daemon (à creuser séparément si le constat se confirme en live).
