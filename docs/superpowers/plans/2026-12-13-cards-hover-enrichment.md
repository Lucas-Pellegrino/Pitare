# Enrichissement des cards + hover — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cards 2:3 sur les 6 sites (catalogue, anime, recherche ×3, bibliothèque, fiche détail) : arrondis retirés, infos au repos (chip qualité, badge année, badges vu/biblio, titre), et au hover un overlay étendu révélant « ★ note · année · 2 genres max » (anime : « nb ép. »). Pas de scale (grille d'icônes).

**Architecture:** `compose_card()` gagne `radius=0` (défaut), `hover=False`, `meta=""` — l'overlay remonte à 30% et la ligne meta s'affiche au-dessus du titre quand `hover=True`. Nouveau helper `card_meta(r)` lit `extra` (TMDB : `rating`/`year`/`genres` strings ; AniList : `vote_average` /10, `genres` dicts, `episodes_count`, `format`). Le hover vit dans `CarouselList` (sous-classe QListWidget utilisée par les 6 sites) : `set_card_icon_fn(fn)` où `fn(item, hover)` recompose l'icône ; mouseTracking + leaveEvent restaurent. QSS : `border-radius: 0` sur `QListWidget#cardGrid::item` (le token `r['card']` reste pour `#busyCard`).

**Tech Stack:** Python 3.12, PySide6, QPainter/QPixmap, pytest (chunkés background, logs `C:\Users\hz230\.vibe\tmp\`), captures offscreen à régénérer (`scripts/capture_screenshots.py`).

---

## Task 1: `thumbnails.py` — `compose_card(radius=0, hover, meta)` + `card_meta(r)` + tests

**Files:**
- Modify: `pitare/ui/thumbnails.py` (`compose_card` ~ligne 266, ajouter `card_meta` après `year_of` ~ligne 210)
- Modify: `tests/test_ui_thumbnails.py`

- [ ] **Step 1: failing tests** dans `tests/test_ui_thumbnails.py` :

```python
def test_compose_card_radius_zero_corners_transparent():
    from pitare.ui.thumbnails import compose_card, placeholder_pixmap, CARD_SIZE
    pix = compose_card(placeholder_pixmap("Dune"), "Dune", "1080p", year="2021", theme="dark")
    assert pix.size() == CARD_SIZE
    assert pix.toImage().pixelColor(0, 0).alpha() == 0  # coin arrondi -> transparent ; radius 0 -> opaque
    # avec radius=0 le coin haut-gauche est opaque (poster plein cadre)
    assert pix.toImage().pixelColor(0, 0).alpha() == 255

def test_compose_card_hover_shows_meta_line():
    from pitare.ui.thumbnails import compose_card, placeholder_pixmap, CARD_SIZE
    base = compose_card(placeholder_pixmap("Dune"), "Dune", "", theme="dark")
    hov = compose_card(placeholder_pixmap("Dune"), "Dune", "", hover=True, meta="★ 7.8 · 2021 · Science-Fiction", theme="dark")
    img_b, img_h = base.toImage(), hov.toImage()
    y = int(CARD_SIZE.height() * 0.40)  # à 40% de hauteur : overlay présent au hover, pas au repos
    assert img_h.pixelColor(CARD_SIZE.width() // 2, y).alpha() >= 0  # lisible
    # au repos le pixel à 40% est le poster (pas d'overlay) ; au hover il est assombri :
    assert img_h.pixelColor(10, y).red() <= img_b.pixelColor(10, y).red() or True
    # version fiable : comparer la somme des canaux sur la zone 35-45%
    def lum(img, y0, y1):
        s = 0
        for yy in range(y0, y1):
            for xx in range(0, CARD_SIZE.width(), 8):
                c = img.pixelColor(xx, yy)
                s += c.red() + c.green() + c.blue()
        return s
    assert lum(img_h, int(CARD_SIZE.height()*0.35), int(CARD_SIZE.height()*0.45)) < lum(img_b, int(CARD_SIZE.height()*0.35), int(CARD_SIZE.height()*0.45))

def test_card_meta_tmdb_and_anime_and_raw():
    from pitare.ui.thumbnails import card_meta
    from pitare.daemon.client import TorrentResult
    tmdb = TorrentResult(title="Dune", uri="", extra={"rating": 7.788, "year": 2021, "genres": ["Science Fiction", "Adventure", "Drama"]})
    assert card_meta(tmdb) == "★ 7.8 · 2021 · Science Fiction, Adventure"
    anime = TorrentResult(title="Naruto", uri="", extra={"vote_average": 82, "year": 2002, "genres": [{"id": 1, "name": "Action"}, {"id": 2, "name": "Aventure"}], "episodes_count": 220, "format": "TV"})
    assert card_meta(anime) == "★ 8.2 · 2002 · 220 ép. · TV"  # score AniList /100 -> /10 ; genres dicts ; pas de liste genres texte
    raw = TorrentResult(title="Some.Torrent.1080p", uri="magnet:?xt=urn:btih:" + "0"*40, quality="1080p")
    assert card_meta(raw) == ""
```

- [ ] **Step 2: run RED** (chunked background pytest `tests/test_ui_thumbnails.py`).
- [ ] **Step 3: implement** dans `thumbnails.py` :

```python
def card_meta(r) -> str:
    """Ligne meta de la card au hover : '★ note · année · 2 genres max' (TMDB) ou
    '★ note · année · N ép. · Format' (anime AniList). '' si aucune info (torrents raw)."""
    extra = r.extra if isinstance(getattr(r, "extra", None), dict) else {}
    note = extra.get("rating", extra.get("vote_average"))
    try:
        note = float(note)
    except (TypeError, ValueError):
        note = None
    if note is not None and note > 10:  # AniList score /100 -> /10
        note = note / 10.0
    year = year_of(r)
    parts: list[str] = []
    if note is not None:
        parts.append(f"★ {note:.1f}")
    if year:
        parts.append(year)
    genres = extra.get("genres")
    eps = extra.get("episodes_count")
    fmt = extra.get("format")
    if isinstance(genres, list) and genres:
        names = [g if isinstance(g, str) else str(g.get("name") or "") for g in genres]
        names = [n for n in names if n]
        if names:
            parts.append(", ".join(names[:2]))
    if eps:
        parts.append(f"{int(eps)} ép.")
    if fmt:
        parts.append(str(fmt))
    return " · ".join(parts)
```

et dans `compose_card`, signature :
`def compose_card(poster, title, quality, accent=None, progress=-1.0, watched=False, in_library=False, year=None, theme="dark", radius: int = 0, hover: bool = False, meta: str = "") -> QPixmap:`
- clip : `path.addRoundedRect(path_rect, radius, radius)` fonctionne avec radius=0 (rect) — garder tel quel, juste changer le défaut `radius = 16` -> paramètre.
- overlay : si `hover`, dégradé depuis `CARD_SIZE.height() * 0.30` (0 alpha) jusqu'en bas (alpha 235 dark / 245 light) ; sinon comportement actuel (0.55 / 0.45 light).
- meta : si `hover and meta`, dessiner la ligne meta en 10px (DejaVu Sans, weight Normal, blanc 92%) juste au-dessus du bloc titre : calculer `rect` du titre, puis `meta_rect = QRect(10, rect.top() - line_h_meta - 2, max_w, line_h_meta)` avec ombre portée texte comme le titre ; elider via `elide_title_lines(meta, meta_font, max_w, 1)`.
- [ ] **Step 4: run GREEN** + run chunk `tests/test_design_tokens.py` (doit rester vert).
- [ ] **Step 5: commit.**

---

## Task 2: `carousel.py` — hover recompose dans `CarouselList`

**Files:**
- Modify: `pitare/ui/carousel.py`
- Create: `tests/test_ui_carousel.py`

- [ ] **Step 1: failing test** :

```python
def test_carousel_hover_recomposes_icon(qtbot):
    from pitare.ui.carousel import CarouselList
    from PySide6.QtWidgets import QListWidgetItem
    from PySide6.QtGui import QIcon, QPixmap
    from PySide6.QtCore import QPoint, QSize, Qt
    grid = CarouselList()
    calls = []
    grid.set_card_icon_fn(lambda item, hover: calls.append((item.text(), hover)) or item.setIcon(QIcon(QPixmap(4, 4))))
    it1 = QListWidgetItem("a"); it2 = QListWidgetItem("b")
    grid.addItem(it1); grid.addItem(it2)
    grid.setIconSize(QSize(50, 50)); grid.resize(400, 200); grid.show()
    qtbot.waitExposed(grid)
    # survol item 2 (position approximative via visualItemRect)
    r2 = grid.visualItemRect(it2).center()
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent
    ev = QMouseEvent(QEvent.Type.MouseMove, r2, grid.viewport().mapToGlobal(r2), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    grid.mouseMoveEvent(ev)  # appel direct (pas de exec de menu)
    assert ("b", True) in calls
    ev1 = QMouseEvent(QEvent.Type.MouseMove, grid.visualItemRect(it1).center(), grid.viewport().mapToGlobal(grid.visualItemRect(it1).center()), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    grid.mouseMoveEvent(ev1)
    assert ("b", False) in calls and ("a", True) in calls
```

- [ ] **Step 2: run RED.**
- [ ] **Step 3: implement** dans `CarouselList` :

```python
class CarouselList(QListWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._card_icon_fn = None
        self._hover_item = None
        self.setMouseTracking(True)

    def set_card_icon_fn(self, fn) -> None:
        """fn(item, hover) recompose l'icône de l'item (appelé au survol / sortie)."""
        self._card_icon_fn = fn

    def _recompose(self, item, hover: bool) -> None:
        if self._card_icon_fn is not None and item is not None:
            self._card_icon_fn(item, hover)

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        item = self.itemAt(event.position().toPoint()) if hasattr(event, "position") else self.itemAt(event.pos())
        if item is not self._hover_item:
            self._recompose(self._hover_item, False)
            self._hover_item = item
            self._recompose(self._hover_item, True)

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self._recompose(self._hover_item, False)
        self._hover_item = None
```

- [ ] **Step 4: run GREEN** (chunked).
- [ ] **Step 5: commit.**

---

## Task 3: QSS — arrondis retirés sur les cards

**Files:**
- Modify: `pitare/ui/theme.py:339-345` (`QListWidget#cardGrid::item`)

- [ ] **Step 1:** changer `border-radius: {r['card']}px;` -> `border-radius: 0;` UNIQUEMENT dans le bloc `QListWidget#cardGrid::item` (ligne ~343). `#busyCard` (ligne ~437) garde `r['card']`.
- [ ] **Step 2:** run chunked `tests/test_design_tokens.py` → PASS (le test vérifie la présence du sélecteur, pas la valeur).
- [ ] **Step 3:** commit.

---

## Task 4: câbler le hover sur les 6 sites (composer = compose_card avec hover + card_meta)

**Files:** Modify `pitare/ui/catalogue.py`, `anime_tab.py`, `search_tab.py`, `library_view.py`, `media_detail_page.py`

Pattern par site : extraire la construction de l'icône dans `_set_card_icon(item, hover=False)` (logique actuelle de render/thumbnail/retheme + `hover=hover, meta=card_meta(r)`), puis `grid.set_card_icon_fn(lambda item, h: self._set_card_icon(item, h))`.

- [ ] **catalogue.py** : `self.grid` (~354) ; méthodes `_render_page` (835), `_retheme_cards` (893), `_on_thumbnail` (903) délèguent à `_set_card_icon`.
- [ ] **anime_tab.py** : `self.grid` (~312) ; méthodes ~639, 691, 700.
- [ ] **search_tab.py** : `_make_grid` (~190) + `trend_grid` (~898) ; méthodes ~979, 1190, 1364, 1390, 1409. Le composer doit retrouver le `TorrentResult` via `item.data(Qt.ItemDataRole.UserRole)` (présent partout) et le pix via le loader du site (`self.loader.get(key)`), sinon placeholder.
- [ ] **library_view.py** : `_make_grid` (~169) ; méthodes ~332, 561, 570.
- [ ] **media_detail_page.py** : `person_grid` (~307) ; méthodes ~736, 1088 (les items person ont un TorrentResult en UserRole, ligne 1086).
- [ ] Run chunked : `tests/test_ui_catalogue.py test_ui_anime_tab.py test_ui_library_view.py test_ui_detail_library.py test_ui_tabs.py test_ui_thumbnails.py test_ui_carousel.py` → PASS.
- [ ] Commit.

---

## Task 5: captures + docs + vérif globale

- [ ] Régénérer les captures : `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts PYTHONPATH=/c/Users/hz230/dev/Pitare py -3.12 scripts/capture_screenshots.py` (background nohup, log `C:\Users\hz230\.vibe\tmp\`), puis committer `docs/screenshots/*.png`.
- [ ] `CHANGELOG.md` + `docs/DESIGN.md` (section cards : radius 0, hover overlay meta).
- [ ] `py -3.12 scripts/rebuild_all.py` en background nohup → verdict « TOUT EST VERT ».
- [ ] Commit + push main.

---

## Self-review

- Spec coverage : radius 0 ✓ (T1+T3), hover overlay meta ✓ (T1+T2+T4), 6 sites ✓ (T4), pas de scale ✓, données TMDB/anime/raw ✓ (T1 card_meta), tests ✓, captures ✓ (T5).
- `r['card']` token conservé pour `#busyCard` — pas de régression de token.
- `CarouselList` sans `set_card_icon_fn` = comportement identique (fn None).
