# Design — Enrichissement des cards + hover (2026-12-13)

> Spec validée avec l'utilisateur le 2026-12-13 : option retenue = **overlay étendu au
> hover, pas de scale** (pattern Jellyfin/Overseerr en grille) + **arrondis retirés** ;
> infos au repos = chip qualité + badge année + badges vu/bibliothèque + titre ;
> au hover en plus = ligne « ★ note · année · 2 genres max » (anime : « nb ép. »).

## Recherche (2025) retenue

- Grille de posters (notre cas) : Jellyfin/Overseerr = overlay dégradé qui s'étend au
  hover + bordure accent, **pas de scale** (le scale 1.4x Netflix ne marche qu'en
  carrousel ; en grille d'icônes ça reflow tout).
- Badges permanents en haut (résolution/année) = norme Sonarr/Radarr/Overseerr.
- Overlay au hover : titre + ★ note + année + 2 genres max, fond dégradé lisible sur tout
  poster (WCAG AA sur le texte).

## État actuel

- Cards = icônes peintes par `compose_card()` (QPixmap 200×267, `CARD_SIZE`, radius 16)
  dans des `QListWidget#cardGrid` sur **6 sites** : `catalogue.py` (films/séries),
  `anime_tab.py`, `search_tab.py` (résultats TMDB/anime/raw + home tendances),
  `library_view.py`, `media_detail_page.py` (personnes + similaires).
- QSS `QListWidget#cardGrid::item` : `border-radius: {r['card']}px`, hover = bordure accent
  (déjà là). `r['card']` (16) aussi utilisé par `#busyCard` → on ne touche pas au token,
  on met `border-radius: 0` explicitement sur `#cardGrid::item`.
- Données dispo dans `TorrentResult.extra` partout : TMDB → `rating`, `year`, `genres`
  (liste de noms) ; AniList → `vote_average`, `genres` (liste de dicts), `episodes_count`,
  `format`, `year`. Torrents raw → rien (pas de meta, juste titre + qualité).

## Design retenu

### 1. `compose_card(..., radius=0, hover=False, meta="")` dans `thumbnails.py`

- `radius=0` par défaut (arrondis retirés, per spec) — le clip QPainterPath devient un rect.
- Au repos : inchangé (poster, overlay bas 55%, chip qualité, badge année, badges
  vu/bibliothèque, barre de progression, titre 2 lignes).
- `hover=True` : overlay dégradé remonté (depuis ~30% de hauteur, plus opaque en bas),
  + ligne meta au-dessus du titre : `★ 7.8 · 2021 · Science-Fiction, Aventure`
  (2 genres max, elidés) ; anime : `★ 82 · 2019 · 24 ép. · TV` si `episodes_count`/`format`.
  La meta est fournie par l'appelant (string prête), compose_card ne connaît pas les extra.
- Note ★ : `★` + note sur 10 arrondie 1 décimale (`rating` ou `vote_average`), ou score
  AniList /10 (`vote_average` déjà en /10 côté `anime_to_result`… vérifier : AniList score
  est /100 → `anime_to_result` met `vote_average: entry.score` ; si score > 10, diviser par 10).

### 2. `card_meta(r)` helper dans `thumbnails.py`

Construit la string meta depuis `extra` : `★ {note} · {année} · {g1, g2}` (genres TMDB =
strings, AniList = dicts `{name}`), anime : `{episodes_count} ép.` + `format`. Retourne ""
si aucune info (torrents raw).

### 3. `CardGrid(QListWidget)` (nouveau, `pitare/ui/card_grid.py`)

Sous-classe de QListWidget qui encapsule le hover :
- `setMouseTracking(True)`, `set_composer(fn)` où `fn(item) -> QIcon` recompose l'icône
  (avec `hover=True` pour l'item survolé, `False` sinon).
- Au `mouseMoveEvent` : `itemAt(pos)` ; si changement de hover, restaure l'ancien item et
  recompose le nouveau avec hover. Au `leaveEvent` : restaure.
- Les 6 sites remplacent leur `QListWidget` + `setObjectName("cardGrid")` par
  `CardGrid` + `setObjectName("cardGrid")` et passent un composer qui appelle
  `compose_card(..., hover=h, meta=card_meta(r))`. Le reste (setIconSize, itemActivated,
  `_thumb_items`, rethème) est inchangé.

### 4. QSS (`theme.py`)

`QListWidget#cardGrid::item { border-radius: 0; }` (hover/selected inchangés, bordure
accent déjà là). `#busyCard` garde `r['card']`.

### 5. Tests

- `tests/test_ui_thumbnails.py` (existe ?) : `compose_card(radius=0)` → pixels des coins
  transparents (plus d'arrondi) ; `hover=True` → overlay présent plus haut (pixel alpha
  non nul à 40% de hauteur) ; `card_meta` TMDB/anime/raw.
- `tests/test_ui_card_grid.py` : CardGrid avec composer bidon — survol item 2 → item 1
  restauré hover=False, item 2 hover=True ; leave → tout restauré.
- `test_design_tokens.py` doit rester vert (QSS valide, états présents).
- Captures `scripts/capture_screenshots.py` à régénérer + committer (règle AGENTS.md).

## Hors scope

- Scale/zoom au hover (refusé, reflow en grille).
- Refonte en widgets custom (trop invasif pour le gain).
- Badges HDR/age rating (pas de données fiables côté TMDB search item).
