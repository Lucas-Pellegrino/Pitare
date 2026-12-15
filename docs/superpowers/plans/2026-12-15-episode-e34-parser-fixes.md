# Fix parser épisode « E34 » / « [34] » + titre « Ranma1/2 » — Plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Corriger la pertinence des résultats d'épisodes (capture utilisateur : « Ranma 1/2 S01E34 » renvoie des dramas coréens « E34 » à 2256 seeds, et le bon fansub `[Nekomoe kissaten][Ranma ½ 2024][34](1080p)[JPSC]` affiche « — » en colonne Épisode et est noyé sous le junk).

**Architecture:** Tout se passe côté client Python dans `pitare/daemon/client.py` (parse des noms de torrents) — aucun changement daemon/Go. Trois racines prouvées par les reviewers glm et kimi : (1) `_EP_TOKEN_RE` a un lookbehind `(?<![0-9A-Za-z])` qui tue la branche `" E34"` ; (2) le format fansub `[34]` n'est reconnu nulle part ; (3) `fold_ascii("Ranma1/2")` -> `"ranma1 2"` != `"ranma 1 2"` donc `_title_score` du vrai titre TMDB vaut 0.0 et les seeders départagent.

**Tech Stack:** Python 3.12 (`py -3.12`), pytest (lancers par fichiers, jamais de run full), regex `re`.

## Task 1 — Tests de régression (en échec d'abord)

**Files:**
- Modify: `tests/test_daemon_client.py` (ajouter à la fin du fichier)

- [ ] **Step 1: Ajouter les tests suivants** (les 5 titres exacts de la capture utilisateur) :

```python
def test_episode_conflict_e34_marker_other_series():
    """' E34' doit être reconnu comme marqueur d'épisode : un nom d'AUTRE série
    avec ce marqueur et aucun token du titre est un conflit (capture Ranma S01E34 :
    'Jeong Do Jeon E34 ...', 'The Legendary Witch E34 ...' à 2256 seeds)."""
    from pitare.daemon.client import _episode_conflict

    assert _episode_conflict(
        "Jeong Do Jeon E34 2014-05-04 HDTV H264 720p-WITH [CTRG]",
        1, 34, 34, title="Ranma1/2", alt_titles=["Ranma ½", "Ranma"])
    assert _episode_conflict(
        "The Legendary Witch E34 150215 HDTV H264 720p-WITH1",
        1, 34, 34, title="Ranma1/2", alt_titles=["Ranma ½", "Ranma"])
    assert _episode_conflict(
        "The Woman Who Married Three Times E34 2014-03-09 HDTV H264 720p",
        1, 34, 34, title="Ranma1/2", alt_titles=["Ranma ½", "Ranma"])
    # pas de régression : 'E27' pour un épisode 34 reste un conflit de numéro
    assert _episode_conflict("Naruto E27 1080p", 1, 34, 34, title="Ranma1/2")
    # date '2014-05-04' : PAS un numéro d'épisode
    assert not _episode_conflict("Some Movie 2014-05-04 1080p", 1, 34, 34, title="Some Movie")


def test_episode_cell_label_bracketed_anime_number():
    """Format fansub '[34]' : reconnu comme l'épisode demandé (label exact),
    '(1080p)' non reconnu, '[2024]' (année) non reconnu, '[01-12]' (pack) non reconnu."""
    from pitare.daemon.client import episode_cell_label

    assert episode_cell_label("[Nekomoe kissaten][Ranma ½ 2024][34](1080p)[JPSC]",
                              1, 34, 34) == ("S01E34", True)
    assert episode_cell_label("(1080p) Blu-ray", 1, 34, 34) == ("", False)
    assert episode_cell_label("Movie [2024] 1080p", 1, 34, 34) == ("", False)
    assert episode_cell_label("Pack [01-12] 1080p", 1, 34, 34) == ("", False)


def test_title_score_glued_fraction_title():
    """Le titre TMDB réel est 'Ranma1/2' (sans espace) : il doit scorer comme 'Ranma 1/2'."""
    from pitare.daemon.client import _title_score

    good = "[Nekomoe kissaten][Ranma ½ 2024][34](1080p)[JPSC]"
    assert _title_score("Ranma1/2", good) == 1.0
    assert _title_score("Ranma 1/2", good) == 1.0
    assert _title_score("Ranma1/2", "Jeong Do Jeon E34 2014-05-04 HDTV 720p-WITH [CTRG]") == 0.0


def test_sort_episode_streams_ranma_e34_capture_regression():
    """Repro exacte de la capture utilisateur (Ranma 1/2, S01E34, absolute=34) :
    les 4 résultats hors sujet sont écartés, le fansub Ranma est seul en tête."""
    from pitare.daemon.client import TorrentResult, _sort_episode_streams

    rs = [
        TorrentResult(title="Jeong Do Jeon E34 2014-05-04 HDTV H264 720p-WITH [CTRG]", uri="j1", seeders=2256),
        TorrentResult(title="The Legendary Witch E34 150215 HDTV H264 720p-WITH1", uri="j2", seeders=1435),
        TorrentResult(title="The Woman Who Married Three Times E34 2014-03-09 HDTV H264 720p", uri="j3", seeders=735),
        TorrentResult(title="[Nekomoe kissaten][Ranma ½ 2024][34](1080p)[JPSC]", uri="g1", seeders=53),
        TorrentResult(title="Голодные игры: Сойка-пересмешница. Часть I 1080p", uri="j4", seeders=17),
    ]
    out = _sort_episode_streams(rs, 1, 34, "Ranma1/2", absolute=34,
                                alt_titles=["Ranma ½", "Ranma", "らんま1/2"])
    uris = [r.uri for r in out]
    assert "j1" not in uris and "j2" not in uris and "j3" not in uris
    assert uris[0] == "g1"
```

- [ ] **Step 2: Run pour vérifier l'échec**

Run: `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_daemon_client.py -q -k "e34_marker or bracketed_anime or glued_fraction or ranma_e34_capture"`
Expected: 4 FAILED (les fonctions/matchs n'existent pas encore).

## Task 2 — Fix du parseur d'épisode dans `pitare/daemon/client.py`

**Files:**
- Modify: `pitare/daemon/client.py:218` (`_EP_TOKEN_RE`), lignes 251/299/304/320 (utilisations), ajout de `_episode_candidates` + `_ANIME_BRACKET_EP_RE` après la ligne 218, `episode_cell_label` (ligne 251), `_is_exact` dans `_sort_episode_streams` (lignes 331-337, suppression de `abs_pat` ligne 332).

- [ ] **Step 3: Remplacer la regex et ajouter le helper**

```python
# numéro d'épisode "nu" : précédé d'un tiret ou de "E" isolé ("- 27", " E27") —
# exclut les années (19xx/20xx > 999), les dates ("2014-05-04" : le tiret est
# précédé d'un chiffre), les résolutions ("1080p" collé), les tailles ("1.3 Go").
# Le lookbehind ne bloque que les CHIFFRES : "Witch E34" (lettre avant l'espace)
# doit matcher.
_EP_TOKEN_RE = re.compile(r"(?<![0-9])(?:-\s*(\d{1,3})(?![0-9.])|\s[Ee]\s*(\d{1,3})\b)")
# format fansub anime : "[34]" / "(34)" — 1 à 3 chiffres suivis du crochet fermant,
# donc ni "(1080p)", ni "[2024]" (4 chiffres), ni "[01-12]" (pack, tiret avant le ']')
_ANIME_BRACKET_EP_RE = re.compile(r"[\[(]\s*(\d{1,3})(?!\d)\s*[\])]")


def _episode_candidates(name: str) -> list:
    """Numéros d'épisode 'nus' d'un nom de release : '- 27', ' E27', puis en
    repli le format fansub anime '[34]' / '(34)' quand aucun autre marqueur."""
    name = name or ""
    found = [int(a or b) for a, b in _EP_TOKEN_RE.findall(name)]
    if not found:
        found = [int(v) for v in _ANIME_BRACKET_EP_RE.findall(name)]
    return found
```

- [ ] **Step 4: Remplacer les 4 utilisations** — ligne 251, 299, 304 :
  `cands = [int(a or b) for a, b in _EP_TOKEN_RE.findall(name)]` -> `cands = _episode_candidates(name)`
  (et `cands0` idem ligne 299) ; ligne 320 : `if pairs or _EP_TOKEN_RE.search(name):` -> `if pairs or _episode_candidates(name):`

- [ ] **Step 5: `_is_exact` dans `_sort_episode_streams`** — supprimer `abs_pat` (ligne 332) et réécrire :

```python
    def _is_exact(r) -> bool:
        name = r.title or ""
        if pat.search(name):
            return True
        _label, exact = episode_cell_label(name, season, episode, absolute,
                                          last_season=last_season,
                                          season_episode_count=season_episode_count)
        return exact
```

(Compat : « Naruto - 27 » avec absolute=27 -> `episode_cell_label` rend exact ; « Naruto S02E27 » ne matche ni `pat` ni le label exact — test existant couvert.)

- [ ] **Step 6: Run tests** — `py -3.12 -m pytest tests/test_daemon_client.py -q` -> tous PASS (y compris les 4 nouveaux).

## Task 3 — Fix fraction collée dans `_title_tokens`

**Files:**
- Modify: `pitare/daemon/client.py:180-191` (`_title_tokens`)

- [ ] **Step 7: Insérer la normalisation avant `fold_ascii`**

```python
def _title_tokens(text: str) -> list:
    """..."""
    from ..search_queries import fold_ascii

    # fraction collée : 'Ranma1/2' et 'Ranma 1/2' doivent donner les mêmes tokens
    text = re.sub(r"(?<=[A-Za-z])(?=[1-9]/[2-9])", " ", text or "")
    seen = set()
    ...
```

- [ ] **Step 8: Run tests** — `py -3.12 -m pytest tests/test_daemon_client.py tests/test_episode_queries.py -q` -> PASS.

## Task 4 — Vérification globale + commit

- [ ] **Step 9: Repro hors tests** des 5 titres de la capture via `_sort_episode_streams` (script one-liner `py -3.12 -c ...`) -> le fansub Ranma seul en tête.
- [ ] **Step 10: Run chunk de tests concernés** : `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_daemon_client.py tests/test_episode_queries.py tests/test_anime.py tests/test_ui_media_detail.py tests/test_ui_shortcuts.py -q` -> PASS.
- [ ] **Step 11: Commit**

```bash
git add pitare/daemon/client.py tests/test_daemon_client.py
git commit -m "fix(search): parse 'E34'/'[34]' et titre 'Ranma1/2' — les épisodes ne renvoient plus d'autres séries ni '—'"
```

## Hors scope (P1, plus tard)
- Policy providers : `empty` ne doit plus compter comme échec ; agréger les events par provider/épisode (kimi). Fallback « mieux vaut du bruit que rien » conservé (choix glm).
