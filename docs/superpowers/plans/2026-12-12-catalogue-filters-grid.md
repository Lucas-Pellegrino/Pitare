# Catalogue : filtres compacts + vraies grilles de cards — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sur les pages catalogue (onglets Films/Séries du `CatalogueWidget` et onglet Anime), (1) réorganiser la barre de filtres pour qu'elle tienne en 2 lignes max au lieu de 3+ (tri + compteur remontés sur la ligne de la liste), et (2) remplacer le slider horizontal de cards par une vraie grille classique qui wrappe en lignes avec scroll vertical.

**Architecture:** Aucun nouveau composant. Côté grille, un seul fait change tout : en `IconMode`, `LeftToRight + setWrapping(True)` produit une grille row-major (les cartes passent à la ligne suivante), tandis que `TopToBottom + setWrapping(True)` — ce que le code fait aujourd'hui — produit une ligne horizontale qui déborde (mesuré, voir Faits). Côté filtres, on déplace des widgets existants entre deux layouts sans changer les signaux ni la logique métier. Le pager (Précédent/Page/Suivant, `PAGE_SIZE = 24`) est conservé : la grille wrappe dans la page courante et scrolle verticalement.

**Tech Stack:** Python 3.12 + PySide6 (Qt offscreen pour les tests), pytest, repo `C:\Users\hz230\dev\Pitare`, branche `main`. Fichiers CRLF (`py -3.12` pour éditer, pas `python3`). pytest et captures **uniquement en background** via `tools.process.start` avec logs dans `C:\Users\hz230\.vibe\tmp\*.log` (un run foreground est tué par le watchdog vers 65 %).

## Faits établis (ne pas re-mesurer)

Sonde offscreen (`QT_QPA_PLATFORM=offscreen`, viewport 1200×640, icon 200×300, 24 items, `QListWidget.IconMode`) :

| flow | wrap | rendu mesuré |
|---|---|---|
| `LeftToRight` | `True` | **grille row-major** : items 0-4 à y=16, item 5 à (16, 336) |
| `LeftToRight` | `False` | ligne horizontale, item 5 à x=1116 (hors viewport) |
| `TopToBottom` | `True` | **ligne horizontale qui déborde** (identique au cas ci-dessus) ← état actuel du code |
| `TopToBottom` | `False` | colonne verticale |

Donc le `setFlow(TopToBottom)` + `setWrapping(True)` actuel dans `catalogue.py:293-294`, `anime_tab.py:265-266`, `media_detail_page.py:302-303`, `search_tab.py:1274-1276` et `library_view.py:202-204` rend un **slider horizontal** (capture #2), pas une grille. La vraie grille = `LeftToRight + setWrapping(True)` + scrollbar verticale `AsNeeded` + horizontale `AlwaysOff`. `CARD_SIZE = QSize(200, 267)`, spacing 16 (`thumbnails.py:13`).

## Fichiers touchés

- `pitare/ui/catalogue.py` — grille (lignes 290-305) + barre de filtres (lignes 141-213)
- `pitare/ui/anime_tab.py` — grille (lignes 262-276) + barre de filtres (lignes 143-215)
- `pitare/ui/search_tab.py` — `_apply_grid_flow` (lignes 1266-1282)
- `pitare/ui/library_view.py` — `_apply_grid_flow` (lignes 198-209)
- `pitare/ui/media_detail_page.py` — `person_grid` (lignes 299-309)
- `pitare/ui/carousel.py` — docstring à corriger (le minimum à une carte ne sert qu'au mode carrousel)
- Tests : `tests/test_ui_catalogue.py`, `tests/test_ui_anime_tab.py`, `tests/test_ui_search_sections.py` (ligne 212), `tests/test_ui_library_view.py` (ligne 77), `tests/test_ui_media_detail.py`
- `CHANGELOG.md` (Unreleased) + `docs/screenshots/*.png` (captures à régénérer, règle AGENTS.md #8)

Aucune clé i18n nouvelle (on réutilise `catalog.list`, `filter.sort`, `anime.filter.sort`, etc.) → `tests/test_i18n.py` inchangé. Aucun changement QSS prévu → `tests/test_design_tokens.py` doit rester vert.

---

### Task 1: Catalogue — grille wrapping + barre de filtres en 2 lignes (TDD)

**Files:**
- Modify: `pitare/ui/catalogue.py:141-213` (barre) et `pitare/ui/catalogue.py:290-295` (grille)
- Test: `tests/test_ui_catalogue.py` (ajouts en fin de fichier)

- [ ] **Step 1: écrire les tests rouges** (ajouter à la fin de `tests/test_ui_catalogue.py`) :

```python
def test_grid_is_wrapping_grid(app, catalogue):
    """La grille catalogue est une vraie grille row-major, pas un slider horizontal."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QListWidget

    assert catalogue.grid.flow() == QListWidget.Flow.LeftToRight
    assert catalogue.grid.wrapping() is True
    assert catalogue.grid.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert catalogue.grid.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded


def test_grid_wraps_items_to_next_row(app, tmp_path, monkeypatch):
    """Géométrie : à largeur fixée, la carte d'après la dernière de la 1re ligne
    passe à la ligne suivante (même x, y plus grand) — impossible en slider horizontal."""
    from pitare.ui.thumbnails import CARD_SIZE

    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    items = [TorrentResult(title=f"Item {i}", uri="", media_type="movie", extra={"year": 2000 + i})
             for i in range(10)]
    client = FakeClient(pages={("movies", "popular", 1): items})
    w = CatalogueWidget(client)
    w.ensure_loaded()
    _wait_loaded(w)
    w.resize(1200, 900)
    w.show()
    QTest.qWait(50)
    item_w = CARD_SIZE.width() + 4  # sizeHint = CARD_SIZE + QSize(4, 4)
    cols = max(1, w.grid.viewport().width() // (item_w + 16))
    assert cols >= 2, "fenêtre de test trop étroite pour conclure"
    r0 = w.grid.visualItemRect(w.grid.item(0))
    r1 = w.grid.visualItemRect(w.grid.item(1))
    rc = w.grid.visualItemRect(w.grid.item(cols))
    assert r1.y() == r0.y() and r1.x() > r0.x()          # même ligne, à droite
    assert rc.y() > r0.y() and rc.x() <= r0.x() + 4        # wrap sur la ligne suivante
    w.close()
    w.deleteLater()


def test_filter_bar_is_two_compact_rows(app, catalogue):
    """Barre réorganisée : ligne 1 = liste + tri + compteur + retry (QHBox) ;
    ligne 2 = filtres rapides (FlowLayout). Le tri ne squatte plus la ligne des filtres."""
    top = catalogue.layout().itemAt(0).layout()   # QHBox : liste, tri, stretch, compteur, retry
    filters = catalogue.layout().itemAt(1).layout()  # FlowLayout : genre, année, note, vu, biblio, avancé
    assert top is not None and filters is not None
    sort_pair = catalogue.sort_order.parentWidget()
    count_pair = catalogue.count_label  # QLabel直接 dans la ligne 1
    assert top.indexOf(sort_pair) >= 0
    assert top.indexOf(count_pair) >= 0
    assert filters.indexOf(sort_pair) < 0
    genre_pair = catalogue.genre_filter.parentWidget()
    assert filters.indexOf(genre_pair) >= 0
    assert top.indexOf(genre_pair) < 0
```

- [ ] **Step 2: lancer en background et constater l'échec** (les 3 tests échouent : flow == TopToBottom, wrapping ok mais géométrie horizontale, sort dans la mauvaise ligne) :

```bash
# background obligatoire (watchdog) :
tools.process.start: cd /c/Users/hz230/dev/Pitare && py -3.12 -m pytest tests/test_ui_catalogue.py -q -k "wrapping_grid or wraps_items or two_compact_rows" > C:\Users\hz230\.vibe\tmp\t1.log 2>&1
# puis wait + lire C:\Users\hz230\.vibe\tmp\t1.log -> attendu : 3 failed
```

- [ ] **Step 3: fix grille** dans `pitare/ui/catalogue.py`, remplacer lignes 293-296 :

```python
        self.grid.setFlow(QListWidget.Flow.LeftToRight)  # vraie grille : les lignes wrappent (row-major)
        self.grid.setWrapping(True)
        self.grid.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)  # scroll vertical
        self.grid.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # jamais de scroll horizontal
```

(la ligne `setHorizontalScrollBarPolicy(...AlwaysOff)` existait déjà ligne 296, on la regroupe ; `setResizeMode(Adjust)` ligne 297 reste : recalcule les lignes au resize.)

- [ ] **Step 4: réorganiser la barre de filtres** dans `pitare/ui/catalogue.py`. Remplacer le bloc lignes 141-213 par :

```python
        # ligne 1 : source (liste) + tri + compteur + retry — tout ce qui tient en QHBox
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.list_filter = QComboBox()
        self.list_filter.addItems([tr(key) for key, _ in LISTS_BY_KIND[self.kind]])
        self.list_filter.currentIndexChanged.connect(self.reload)
        bar.addWidget(filter_pair(tr("catalog.list"), self.list_filter))

        self.sort_order = QComboBox()
        self.sort_order.addItems([tr("filter.sort.relevance"), tr("filter.sort.title"), tr("filter.sort.year"), tr("filter.sort.rating")])
        self.sort_order.currentIndexChanged.connect(self._render_page)
        bar.addWidget(filter_pair(tr("filter.sort") + " :", self.sort_order))

        bar.addStretch(1)
        # le compteur vit dans la 1re ligne : jamais rogné par les filtres qui wrappent
        self.count_label = QLabel("")
        self.count_label.setObjectName("subtitle")
        bar.addWidget(self.count_label)
        self.retry_btn = QPushButton(tr("panel.retry"))
        self.retry_btn.setObjectName("secondary")
        self.retry_btn.setVisible(False)
        self.retry_btn.clicked.connect(self.reload)
        bar.addWidget(self.retry_btn)
        layout.addLayout(bar)

        # ligne 2 : filtres rapides, en paires indivisibles (FlowLayout) : wrap propre à la ligne
        bar = FlowLayout()
        bar.setSpacing(8)
        self.genre_filter = QComboBox()
        self.genre_filter.addItem(tr("filter.genre.all"), None)  # peuplee depuis l'API (_start_genres)
        # la liste choisie reste la SOURCE : genre/année filtrent côté client (sauf "by_genre")
        self.genre_filter.currentIndexChanged.connect(self._on_source_filter_changed)
        bar.addWidget(filter_pair(tr("filter.genre") + " :", self.genre_filter))

        self.year_filter = QSpinBox()
        self.year_filter.setRange(1870, 2100)  # bornes validees cote serveur (catalog.go)
        self.year_filter.setSpecialValueText(tr("filter.year.all"))  # value == minimum -> "Toutes"
        self.year_filter.setMaximumWidth(110)
        # connect apres setRange : pas de valueChanged parasite pendant le __init__
        self.year_filter.valueChanged.connect(self._on_source_filter_changed)
        bar.addWidget(filter_pair(tr("filter.year") + " :", self.year_filter))

        self.rating_filter = QComboBox()
        self.rating_filter.addItem(tr("filter.rating.all"), None)
        for note in (6.0, 7.0, 8.0, 9.0):
            self.rating_filter.addItem(f"≥ {note:g}", note)
        self.rating_filter.currentIndexChanged.connect(self._render_page)
        bar.addWidget(filter_pair(tr("filter.rating") + " :", self.rating_filter))

        self.watched_filter = QComboBox()
        self.watched_filter.addItem(tr("filter.watched.all"), None)
        self.watched_filter.addItem(tr("filter.watched.unwatched"), "unwatched")
        self.watched_filter.addItem(tr("filter.watched.watched"), "watched")
        self.watched_filter.currentIndexChanged.connect(self._render_page)
        bar.addWidget(filter_pair(tr("filter.watched") + " :", self.watched_filter))

        self.library_filter = QComboBox()
        self.library_filter.addItem(tr("filter.library.all"), None)
        self.library_filter.addItem(tr("filter.library.in"), "in")
        self.library_filter.addItem(tr("filter.library.out"), "out")
        self.library_filter.currentIndexChanged.connect(self._render_page)
        bar.addWidget(filter_pair(tr("filter.library") + " :", self.library_filter))

        self.adv_btn = QPushButton(tr("catalog.filter.advanced"))
        self.adv_btn.setObjectName("secondary")
        self.adv_btn.setCheckable(True)
        self.adv_btn.toggled.connect(self._toggle_advanced)
        bar.addWidget(self.adv_btn)
        bar.addStretch(1)
        layout.addLayout(bar)
        # chips des filtres actifs (ligne sous la barre de filtres) : recalculés
        # à chaque _render_page, au même endroit que count_label
        self.chips = FilterChips()
        layout.addWidget(self.chips)
```

(Le panneau avancé qui suit — `self.advanced_panel` etc. — est **inchangé**.) Aucun signal ne change : `sort_order.currentIndexChanged → _render_page`, `count_label`/`retry_btn` gardent leurs connexions. Vérifier au passage que `test_count_label_visible_at_narrow_width` (ligne ~262) couvrait la ligne des filtres : le compteur étant remonté ligne 1, il reste visible à toute largeur — le test doit toujours passer, sinon l'adapter (il ne doit pas dépendre de la ligne 2).

- [ ] **Step 5: relancer en background, constater vert** :

```bash
tools.process.start: cd /c/Users/hz230/dev/Pitare && py -3.12 -m pytest tests/test_ui_catalogue.py -q > C:\Users\hz230\.vibe\tmp\t1.log 2>&1
# attendu : all passed (la géométrie wrap + les 2 lignes + tous les tests existants du fichier)
```

- [ ] **Step 6: commit**

```bash
cd /c/Users/hz230/dev/Pitare && git add pitare/ui/catalogue.py tests/test_ui_catalogue.py && git commit -m "fix(ui): catalogue — vraie grille de cards (LeftToRight+wrap, scroll vertical) et barre de filtres sur 2 lignes (tri+compteur en ligne 1)

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
```

---

### Task 2: Onglet Anime — même traitement (grille + tri en ligne 1)

**Files:**
- Modify: `pitare/ui/anime_tab.py:143-215` (barres) et `pitare/ui/anime_tab.py:262-267` (grille)
- Test: `tests/test_ui_anime_tab.py` (ajouts en fin de fichier)

- [ ] **Step 1: tests rouges** (ajouter à la fin de `tests/test_ui_anime_tab.py`) :

```python
def test_grid_is_wrapping_grid(app, browse_calls, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QListWidget
    import pitare.ui.anime_tab as at

    monkeypatch.setattr(at, "default_config_dir", lambda: tmp_path)
    w = at.AnimeTab(client=None)
    w.reload()
    _wait_worker(w)
    assert w.grid.flow() == QListWidget.Flow.LeftToRight
    assert w.grid.wrapping() is True
    assert w.grid.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert w.grid.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    w.close()
    w.deleteLater()


def test_sort_filter_in_top_row(app, browse_calls, tmp_path, monkeypatch):
    """Le tri est sur la 1re ligne (avec liste + recherche + compteur), pas dans la ligne des filtres."""
    import pitare.ui.anime_tab as at

    monkeypatch.setattr(at, "default_config_dir", lambda: tmp_path)
    w = at.AnimeTab(client=None)
    top = w.layout().itemAt(0).layout()
    filters = w.layout().itemAt(1).layout()
    sort_pair = w.sort_filter.parentWidget()
    assert top.indexOf(sort_pair) >= 0
    assert filters.indexOf(sort_pair) < 0
    assert top.indexOf(w.list_filter) >= 0
    assert top.indexOf(w.search_edit) >= 0
    w.close()
    w.deleteLater()
```

(voir en haut de `tests/test_ui_anime_tab.py` pour `_wait_worker` et le fixture `browse_calls` ; `AnimeTab(client=None)` fonctionne car `browse_anime` est mocké — vérifier le constructeur : `self.resolver = TmdbResolver(client, ...)` avec `client=None` doit passer, sinon passer un `FakeClient` bidon.)

- [ ] **Step 2: run background → 2 failed.**

- [ ] **Step 3: fix grille** `anime_tab.py` lignes 265-267, remplacer :

```python
        self.grid.setFlow(QListWidget.Flow.TopToBottom)  # vraie grille qui wrappe
        self.grid.setWrapping(True)
```
par :
```python
        self.grid.setFlow(QListWidget.Flow.LeftToRight)  # vraie grille : les lignes wrappent (row-major)
        self.grid.setWrapping(True)
        self.grid.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)  # scroll vertical
```

- [ ] **Step 4: barre anime** — déplacer le bloc `sort_filter` (lignes ~203-209) de `fbar` vers `bar` (ligne 1), juste avant `bar.addStretch(1)` :

```python
        # dans la ligne 1 (bar), après search_edit :
        self.sort_filter = QComboBox()
        for key, val in SORTS:
            self.sort_filter.addItem(tr(key), val)
        self.sort_filter.currentIndexChanged.connect(self.reload)
        bar.addWidget(filter_pair(tr("anime.filter.sort"), self.sort_filter))
```
et supprimer l'ancien bloc dans `fbar`. Résultat : ligne 1 = liste + recherche + tri + stretch + compteur + retry ; ligne 2 (`fbar`) = Format, Statut, Année, Note min, bouton Avancé, stretch → tient en une ligne à ~1200 px. Chips et panneau avancé inchangés.

- [ ] **Step 5: run background `tests/test_ui_anime_tab.py` → all passed.**

- [ ] **Step 6: commit** (`fix(ui): onglet anime — grille wrapping + tri remonté en ligne 1`).

---

### Task 3: search_tab, library_view, media_detail_page, carousel.py — corriger le « mode grille »

**Files:**
- Modify: `pitare/ui/search_tab.py:1266-1282`, `pitare/ui/library_view.py:198-209`, `pitare/ui/media_detail_page.py:299-309`, `pitare/ui/carousel.py`
- Test: `tests/test_ui_search_sections.py:202-212`, `tests/test_ui_library_view.py:69-77`, `tests/test_ui_media_detail.py` (ajout)

- [ ] **Step 1: tests rouges / à mettre à jour**
  - `tests/test_ui_search_sections.py:212` : remplacer `assert tab.grid.flow() == QListWidget.Flow.TopToBottom` par `assert tab.grid.flow() == QListWidget.Flow.LeftToRight` + ajouter `assert tab.grid.wrapping() is True`. Le test `test_catalog_section_defaults_to_carousel_row` (ligne 202) garde son assert carrousel (LeftToRight + wrap False + hauteur 1 carte) — il doit rester vert tel quel.
  - `tests/test_ui_library_view.py:77` : remplacer `TopToBottom` par `LeftToRight` + `assert grid.wrapping() is True`.
  - Ajouter dans `tests/test_ui_media_detail.py` :

```python
def test_person_grid_is_wrapping_grid(app, detail_page):
    from PySide6.QtWidgets import QListWidget
    assert detail_page.person_grid.flow() == QListWidget.Flow.LeftToRight
    assert detail_page.person_grid.wrapping() is True
```

(vérifier le nom du fixture de page détail dans ce fichier — grep `def .*detail` — et l'adapter.)

- [ ] **Step 2: run background sur les 3 fichiers → échecs attendus** (flow == TopToBottom).

- [ ] **Step 3: fix identique aux 3 endroits** — branche « mode grille » de `_apply_grid_flow` (`search_tab.py:1273-1276` et `library_view.py:201-204`) :

```python
        if self._grid_mode.get(key, False):
            grid.setFlow(QListWidget.Flow.LeftToRight)  # vraie grille : wrap en lignes (row-major)
            grid.setWrapping(True)
            grid.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
```

(la ligne `grid.setVerticalScrollBarPolicy(ScrollBarAlwaysOff)` commune reste : dans ces sections la hauteur est calculée par `_adjust_heights` dans le QScrollArea parent — mécanisme inchangé, il calcule déjà `rows = ceil(n / cols)` avec `cols` selon la largeur, ce qui colle à une grille row-major.)

- `media_detail_page.py:302-303` (`person_grid`) :

```python
        self.person_grid.setFlow(QListWidget.Flow.LeftToRight)  # vraie grille : wrap en lignes
        self.person_grid.setWrapping(True)
        self.person_grid.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
```

- `carousel.py` : corriger le docstring (il ne décrit que le carrousel) :

```python
"""QListWidget de cards : carrousel horizontal (flow LeftToRight, wrap off) ou grille
qui wrappe (LeftToRight + wrap on).

En mode carrousel, un QListView en flow LeftToRight sans wrap a un minimumSizeHint égal
à la largeur TOTALE de la ligne : ce minimum remonte au QScrollArea, puis au
QStackedWidget, puis à la fenêtre (largeur min énorme -> contenu qui déborde
jusqu'au prochain resize). On ramène le minimum à une seule carte.
"""
```

- [ ] **Step 4: run background `tests/test_ui_search_sections.py tests/test_ui_library_view.py tests/test_ui_media_detail.py` → all passed.**

- [ ] **Step 5: commit** (`fix(ui): mode grille des sections recherche/bibliothèque/person = vraie grille LeftToRight+wrap`).

---

### Task 4: Vérification globale, captures, CHANGELOG, push

- [ ] **Step 1: suite complète en 6 groupes background** (jamais de run full foreground, watchdog ~65 %) :

```bash
# chaque groupe en background via tools.process.start, log dans C:\Users\hz230\.vibe\tmp\gN.log
cd /c/Users/hz230/dev/Pitare
py -3.12 -m pytest tests/test_anime.py tests/test_app.py tests/test_burst.py tests/test_config.py tests/test_daemon_client.py tests/test_design_tokens.py -q            # g1
py -3.12 -m pytest tests/test_episode_dialog.py tests/test_episode_queries.py tests/test_i18n.py tests/test_library.py tests/test_player.py tests/test_player_ipc.py -q  # g2
py -3.12 -m pytest tests/test_player_vlc.py tests/test_providers_custom.py tests/test_resources.py tests/test_subtitles.py tests/test_ui_anime_detail.py tests/test_ui_anime_tab.py -q  # g3
py -3.12 -m pytest tests/test_ui_catalogue.py tests/test_ui_command_palette.py tests/test_ui_detail_library.py tests/test_ui_dialogs.py tests/test_ui_downloads_view.py tests/test_ui_filter_chips.py -q  # g4
py -3.12 -m pytest tests/test_ui_filter_layout.py tests/test_ui_hero_banner.py tests/test_ui_icons.py tests/test_ui_library_view.py tests/test_ui_media_detail.py tests/test_ui_mini_player.py -q  # g5
py -3.12 -m pytest tests/test_ui_queue_panel.py tests/test_ui_search_home.py tests/test_ui_search_local.py tests/test_ui_search_sections.py tests/test_ui_settings_view.py tests/test_ui_shortcuts.py tests/test_ui_splash.py tests/test_ui_subtitle_dialog.py tests/test_ui_tabs.py tests/test_ui_thumbnails.py tests/test_ui_toasts.py tests/test_workers.py -q  # g6
# attendu : 6 logs "passed", 0 failed ; test_design_tokens.py et test_i18n.py au vert
```

- [ ] **Step 2: captures d'écran** (règle AGENTS.md #8, background) :

```bash
cd /c/Users/hz230/dev/Pitare && QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py > C:\Users\hz230\.vibe\tmp\shots.log 2>&1
# puis git add docs/screenshots et vérifier le diff (les vues catalogue/anime doivent montrer une grille)
```

- [ ] **Step 3: CHANGELOG.md** — section `## Unreleased`, ajouter :

```markdown
### Fixed
- Catalogue/Anime : les listes de cards sont de vraies grilles (les cards wrappent en lignes,
  scroll vertical) au lieu d'un slider horizontal — y compris le mode grille des sections
  recherche, bibliothèque et filmographie d'une personne.
- Catalogue/Anime : barre de filtres réorganisée sur 2 lignes (liste + tri + compteur en
  haut, filtres rapides en dessous) — l'interface gagne une ligne verticale.
```

- [ ] **Step 4: commit + push** (push autorisé sans redemander) :

```bash
cd /c/Users/hz230/dev/Pitare && git add -A && git commit -m "docs: captures + CHANGELOG grille catalogue et filtres compacts

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>" && git push
```

- [ ] **Step 5: CI** — `gh run list --workflow=test` puis `gh run view <id>` : le run sur le push de `main` doit passer (attendre ~quelques minutes, `gh run watch <id>`).

---

## Self-review (fait à la rédaction)

- **Spec coverage:** filtres mal organisés/prennent de la place → Tasks 1 & 2 (2 lignes, tri+compteur en haut) ; slider horizontal → Tasks 1, 2, 3 (LeftToRight+wrap, preuve géométrique par sonde + test de régression). Captures #1/#2 couvertes. Pager conservé (hors spec, pas touché). Recherche (search_tab) : seul le bug de « mode grille » est corrigé, le carrousel reste le défaut (choix UI existant avec toggle testé).
- **Placeholders:** aucun — chaque étape a son code et sa commande.
- **Cohérence des noms:** `grid`, `list_filter`, `sort_order`, `count_label`, `retry_btn`, `chips`, `advanced_panel` (catalogue) ; `grid`, `list_filter`, `search_edit`, `sort_filter`, `fbar`→ligne 2, `chips`, `advanced_panel` (anime) ; `_apply_grid_flow`, `_grid_mode`, `_adjust_heights` (search/library) ; `person_grid` (detail). Aucun renommage.
- **Pièges AGENTS.md pris en compte:** `py -3.12`, CRLF (éditer via heredoc `py -3.12` ou outil `edit`), pytest/captures background uniquement, i18n fr+en (aucune clé ajoutée), captures à committer, plan avant code, tests rouges d'abord.
