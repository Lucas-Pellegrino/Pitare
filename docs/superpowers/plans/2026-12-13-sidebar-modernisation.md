# Modernisation de la sidebar — Plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sidebar façon Win11 Settings/Explorer : une seule identité visuelle (logo + nom dans la titlebar uniquement), recherche et pastille daemon déplacées DANS la sidebar (la topbar disparaît, le contenu gagne ~60 px de hauteur), navigation en pilules transparentes sans panneau ni label « NAVIGATION », bouton replier centré en pied de page, rail 64 px propre.

**Architecture:** `NavSidebar` reçoit les deux widgets créés par `MainWindow` (`search_btn`, `daemon_btn`) via son constructeur et les place en haut / en pied de page ; en rail ils passent en icône / point coloré via `set_collapsed`. Le QSS évolue : le conteneur `QWidget#sidebar` peint le rail, la liste `QListWidget#sidebarList` devient transparente, les items perdent leur `border-left`. `MainWindow` garde les attributs `self.search_btn` / `self.daemon_label` (mêmes objets) pour ne casser ni raccourcis ni tests existants.

**Tech Stack:** PySide6 (Qt6 + QSS), Python 3.12 (`py -3.12`, jamais `python3`), pytest en runs chunkés background, captures `scripts/capture_screenshots.py` (offscreen), rebuild unique `py -3.12 scripts/rebuild_all.py`.

---

## Spec utilisateur → décisions de design

| Point remonté | Décision |
|---|---|
| Logo + nom en double (titlebar + sidebar) | Le brand (logo `P` + `appName`) est supprimé de la sidebar. Identité unique dans la titlebar (frameless Win11) ou la barre native (`setWindowTitle` déjà en place hors Windows). |
| Fond noir trop présent sur les entrées, look daté | La liste n'est plus un panneau (`bg_rail` + radius + bordure) : `QListWidget#sidebarList` transparente, le conteneur `QWidget#sidebar` peint le rail. Items = pilules `surface_2` au survol, `accent_soft` sélectionnée, **plus de `border-left`**. |
| Label « NAVIGATION » inutile | Widget `nav_label` supprimé + clé i18n `sidebar.nav` retirée (fr + en + liste du test i18n). |
| Bouton replier mal placé + rail moche | Bouton repli en pied de page, **plein large, icône centrée** (`footer.addWidget` direct, QPushButton centre l'icône). En rail : recherche = icône seule, daemon = point coloré (texte masqué), nav = icônes centrées (déjà le cas). |
| Recherche + badge daemon dans la sidebar | La `topBar` (`QWidget#topBar`) est supprimée de `MainWindow` ; `search_btn` (haut de sidebar) et `daemon_label` (pied de page, au-dessus du repli) sont passés au constructeur de `NavSidebar`. |

## File map

- Modify: `pitare/ui/sidebar.py` (réécriture — Task 1)
- Modify: `pitare/ui/main_window.py` (topbar supprimée, widgets câblés — Task 2)
- Modify: `pitare/ui/theme.py` (QSS sidebar/list/items/sideSearch/collapseBtn — Task 3)
- Modify: `pitare/i18n.py` (retire `sidebar.nav` fr+en — Task 4)
- Modify: `tests/test_i18n.py`, `tests/test_ui_tabs.py`, `tests/test_ui_dialogs.py`; Create: `tests/test_ui_sidebar.py`; Modify: `tests/test_design_tokens.py` (+1 test) — Task 5
- Modify: `CHANGELOG.md`, `docs/DESIGN.md` — Task 6
- Run: tests chunkés background, captures, `scripts/rebuild_all.py`, commit + push — Task 7

---

### Task 1: Réécriture de `pitare/ui/sidebar.py`

**Files:**
- Modify: `pitare/ui/sidebar.py` (remplacé intégralement par le contenu ci-dessous)
- Test: `tests/test_ui_sidebar.py` (créé en Task 5)

- [ ] **Step 1: Écrire le nouveau fichier** (éditer via heredoc `py -3.12` + normalisation CRLF, jamais `python3` ; pas de backslash littéral dans les regex des heredocs) :

```python
"""Barre latérale Nocturne — refonte 2026-12-13.

Identité unique : logo + nom de l'app dans la titlebar uniquement (plus de
doublon dans la sidebar). Structure verticale :
  haut   : recherche (plein large ; icône seule en rail)
  centre : navigation en pilules transparentes (pas de panneau, pas de
           border-left, pas de label de section)
  bas    : pastille daemon (texte en déplié, point coloré en rail) puis
           bouton replier plein large, icône centrée

Rail 64 px : labels masqués, tooltips actifs, choix persisté
(settings.sidebar_collapsed via on_toggle).
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from . import icons
from .tokens import tokens

NAV = [
    ("nav.search", "search"),
    ("nav.films", "film"),
    ("nav.series", "tv"),
    ("nav.anime", "sparkles"),
    ("nav.downloads", "download"),
    ("nav.library", "bookmark"),
    ("nav.settings", "settings"),
]

EXPANDED_W = 224
RAIL_W = 64


class NavSidebar(QWidget):
    """Sidebar : recherche en haut, nav au centre, daemon + repli en pied de page."""

    section_changed = Signal(int)

    def __init__(self, tr, theme: str = "dark", collapsed: bool = False, on_toggle=None,
                 search_btn: QPushButton | None = None,
                 daemon_btn: QPushButton | None = None) -> None:
        super().__init__()
        self.setObjectName("sidebar")  # conteneur : peint le fond du rail (QWidget#sidebar)
        self.tr = tr
        self._theme = theme
        self._on_toggle = on_toggle
        self._badges: dict[int, str] = {}
        self._badge_labels: dict[int, QLabel] = {}
        self._search_text = ""
        self._daemon_text = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 12, 0, 12)
        layout.setSpacing(8)

        # --- haut : recherche (bouton créé par MainWindow) ---
        self.search_btn = search_btn
        if self.search_btn is not None:
            self._search_text = self.search_btn.text()
            top_row = QHBoxLayout()
            top_row.setContentsMargins(12, 0, 12, 0)
            top_row.addWidget(self.search_btn)
            layout.addLayout(top_row)

        # --- centre : navigation en pilules ---
        self.list = QListWidget()
        self.list.setObjectName("sidebarList")
        self.list.setIconSize(QSize(18, 18))
        self.list.setSpacing(2)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._nav_items = []
        for key, icon_name in NAV:
            item = QListWidgetItem(tr(key))
            item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            item.setToolTip(tr(key))
            self.list.addItem(item)
            self._nav_items.append((item, icon_name))
        self.list.currentRowChanged.connect(self.section_changed)
        self.list.currentRowChanged.connect(lambda _row: self._refresh_icons())
        layout.addWidget(self.list, 1)
        self.list.verticalScrollBar().valueChanged.connect(lambda _v: self._layout_badges())

        # --- bas : pastille daemon + bouton replier ---
        footer = QVBoxLayout()
        footer.setContentsMargins(12, 0, 12, 0)
        footer.setSpacing(8)
        self.daemon_btn = daemon_btn
        if self.daemon_btn is not None:
            self._daemon_text = self.daemon_btn.text()
            footer.addWidget(self.daemon_btn)
        self.collapse_btn = QPushButton()
        self.collapse_btn.setObjectName("collapseBtn")
        self.collapse_btn.setIcon(icons.icon("chevron-left", 18, tokens(theme)["muted"]))
        self.collapse_btn.setToolTip(tr("sidebar.collapse"))
        self.collapse_btn.setFixedHeight(32)
        self.collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.collapse_btn.clicked.connect(self.toggle_collapsed)
        footer.addWidget(self.collapse_btn)  # plein large : QPushButton centre l'icône
        layout.addLayout(footer)

        self._collapsed = False
        self.set_collapsed(collapsed, animate=False)
        self._refresh_icons()
        self.list.setCurrentRow(0)

    # --- rail collapsible ------------------------------------------------------

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, collapsed: bool, animate: bool = True) -> None:
        self._collapsed = collapsed
        w = RAIL_W if collapsed else EXPANDED_W
        self.setFixedWidth(w)
        # la sidebar vit dans un QSplitter : setFixedWidth ne réajuste pas la
        # section courante -> on force la répartition immédiatement.
        sp = self.parentWidget()
        if isinstance(sp, QSplitter):
            QTimer.singleShot(0, lambda: sp.setSizes([w, max(200, sp.width() - w - sp.handleWidth())]))
        # recherche : texte en déplié, icône seule en rail
        if self.search_btn is not None:
            self.search_btn.setText("" if collapsed else self._search_text)
        # daemon : pastille texte en déplié, point coloré en rail
        self.set_daemon_text(self._daemon_text)
        self.collapse_btn.setToolTip(self.tr("sidebar.expand") if collapsed else self.tr("sidebar.collapse"))
        self.collapse_btn.setIcon(icons.icon("chevron-right" if collapsed else "chevron-left", 18, tokens(self._theme)["muted"]))
        for i, (item, _icon) in enumerate(self._nav_items):
            item.setText("" if collapsed else self.tr(NAV[i][0]))
            item.setTextAlignment(
                Qt.AlignmentFlag.AlignCenter if collapsed
                else Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
        self._refresh_icons()
        self._layout_badges()
        if self._on_toggle is not None:
            self._on_toggle(collapsed)

    def is_collapsed(self) -> bool:
        return self._collapsed

    # --- pastille daemon (texte géré ici pour rester cohérent avec le rail) ----

    def set_daemon_text(self, text: str) -> None:
        """Texte de la pastille daemon ; affiché seulement si la sidebar est dépliée."""
        self._daemon_text = text
        if self.daemon_btn is not None:
            self.daemon_btn.setText("" if self._collapsed else text)

    # --- badges ------------------------------------------------------------------

    def set_badge(self, row: int, text: str | None) -> None:
        """Badge compteur sur l'item `row` (None = aucun)."""
        if text:
            self._badges[row] = str(text)
        else:
            self._badges.pop(row, None)
        self._layout_badges()

    def _layout_badges(self) -> None:
        viewport = self.list.viewport()
        for row, text in self._badges.items():
            if row >= self.list.count():
                continue
            rect = self.list.visualItemRect(self.list.item(row))
            lbl = self._badge_labels.get(row)
            if lbl is None:
                lbl = QLabel(viewport)
                lbl.setObjectName("navBadge")
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self._badge_labels[row] = lbl
            lbl.setText(text)
            if self._collapsed:
                # rail : point badge en coin haut-droit de l'icône
                lbl.setFixedSize(16, 16)
                lbl.setGeometry(rect.right() - 14, rect.top() + 4, 16, 16)
            else:
                lbl.setFixedSize(28, 18)
                lbl.setGeometry(rect.right() - 34, rect.center().y() - 9, 28, 18)
            lbl.setVisible(True)
            lbl.raise_()
        for row, lbl in list(self._badge_labels.items()):
            if row not in self._badges:
                lbl.setVisible(False)

    # --- divers --------------------------------------------------------------------

    def _refresh_icons(self) -> None:
        """Icône : muted au repos, accent sur l'item sélectionné."""
        t = tokens(self._theme)
        row = self.list.currentRow()
        for i, (item, icon_name) in enumerate(self._nav_items):
            color = t["accent"] if i == row else t["muted"]
            item.setIcon(icons.icon(icon_name, 18, color))

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._refresh_icons()
        self.collapse_btn.setIcon(icons.icon("chevron-right" if self._collapsed else "chevron-left", 18, tokens(theme)["muted"]))

    def set_current(self, row: int) -> None:
        self.list.setCurrentRow(row)

    def retranslate(self, tr) -> None:
        self.tr = tr
        for i, (item, _icon) in enumerate(self._nav_items):
            item.setText("" if self._collapsed else tr(NAV[i][0]))
            item.setToolTip(tr(NAV[i][0]))
        if self.search_btn is not None:
            self._search_text = tr("topbar.search.cta")
            self.search_btn.setText("" if self._collapsed else self._search_text)
            self.search_btn.setToolTip(tr("topbar.search.hint"))
        self.collapse_btn.setToolTip(tr("sidebar.expand") if self._collapsed else tr("sidebar.collapse"))
```

- [ ] **Step 2: Commit** `git add pitare/ui/sidebar.py && git commit -m "refactor(ui): sidebar — brand/label NAVIGATION supprimés, slots recherche+daemon, repli centré"` (heredoc + `Generated by Mistral Vibe.` + Co-Authored-By).

### Task 2: `pitare/ui/main_window.py` — topbar supprimée, widgets câblés dans la sidebar

**Files:**
- Modify: `pitare/ui/main_window.py`

- [ ] **Step 1: Remplacer le bloc topbar (lignes ~163-195)** — supprimer `top_widget`/`top`/`root.addWidget(top_widget)` ; créer `search_btn` (objectName `sideSearch`, plus de `setMaximumWidth(480)`, plus de `shadow(...)`) et `daemon_label` AVANT le splitter, puis passer les deux à `NavSidebar` :

```python
        # Recherche (bouton ouvrant la command palette, Ctrl+K) + pastille daemon :
        # ils vivent dans la SIDEBAR (haut / pied de page) — plus de topbar, le
        # contenu principal gagne toute la hauteur (~60 px).
        self.search_btn = QPushButton(tr("topbar.search.cta"))
        self.search_btn.setObjectName("sideSearch")
        self.search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.search_btn.setIcon(ui_icons.icon("search", 16, tokens(settings.theme)["faint"]))
        self.search_btn.setToolTip(tr("topbar.search.hint"))
        self.search_btn.clicked.connect(self._open_palette)
        self.daemon_label = QPushButton("")
        self.daemon_label.setObjectName("daemonPill")
        self.daemon_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.daemon_label.clicked.connect(self._show_daemon_health)

        body = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(body, 1)

        self.sidebar = NavSidebar(
            tr, settings.theme,
            collapsed=settings.sidebar_collapsed,
            on_toggle=self._on_sidebar_toggled,
            search_btn=self.search_btn,
            daemon_btn=self.daemon_label,
        )
        body.addWidget(self.sidebar)
```

(`shadow` reste importé : encore utilisé pour `busy_card` ligne ~311.)

- [ ] **Step 2: `_on_health_done` (lignes ~710-728)** — remplacer les deux `self.daemon_label.setText(...)` par `self.sidebar.set_daemon_text(...)` (garde `self.daemon_label.setStyleSheet(...)` et `setToolTip` tels quels) pour que le texte respecte l'état rail/déplié.
- [ ] **Step 3: Run** `py -3.12 -c "import ast; ast.parse(open('pitare/ui/main_window.py', encoding='utf-8').read())"` puis tests chunkés (Task 7) — Expected: import OK, test daemon de `tests/test_ui_shortcuts.py` toujours vert (`window.daemon_label.text()` inchangé en déplié).
- [ ] **Step 4: Commit** `fix(ui): topbar supprimée — recherche + pastille daemon dans la sidebar`.

### Task 3: QSS — `pitare/ui/theme.py`

**Files:**
- Modify: `pitare/ui/theme.py` (fonction `_qss`, bloc `/* --- sidebar --- */` ~lignes 278-304, règle `#topBar` ~305, règles `#topSearch` ~472-474, pilule `#daemonPill` ~69-76)

- [ ] **Step 1: Remplacer le bloc sidebar** par (braces doublées `{{` obligatoires, `.format`) :

```
/* --- sidebar (conteneur peint le rail, liste transparente : nav en pilules) --- */
QWidget#sidebar {{ background: {t['bg_rail']}; border-right: 1px solid {t['border']}; }}
QListWidget#sidebarList {{
    background: transparent;
    border: none;
    border-radius: 0;
    padding: 0;
    outline: none;
}}
QListWidget#sidebarList:focus {{ border: none; }}
QListWidget#sidebarList::item {{
    transition: {m["fast"]}ms;
    padding: 9px 12px;
    margin: 2px 8px;
    border-radius: {r['sm']}px;
    color: {t['muted']};
    font-weight: 600;
    font-size: {ty['body']}px;
}}
QListWidget#sidebarList::item:hover {{ background: {t['surface_2']}; color: {t['text']}; }}
QLabel#navBadge {{ background: {t['accent']}; color: #ffffff; border-radius: 9px; font-size: 11px; font-weight: 700; }}
QListWidget#sidebarList::item:selected {{
    background: {t['accent_soft']};
    color: {t['text']};
    font-weight: 700;
}}
```

- [ ] **Step 2: Supprimer** `QWidget#topBar {{ border-bottom: 1px solid {t['border']}; }}` ; remplacer les 3 règles `#topSearch` par :

```
QPushButton#sideSearch {{
    background: {t['input']}; border: 1px solid {t['border']}; border-radius: {r['sm']}px;
    color: {t['muted']}; padding: 8px 12px; text-align: left; font-size: {ty['body']}px;
}}
QPushButton#sideSearch:hover {{ background: {t['surface_2']}; color: {t['text']}; border-color: {t['border_strong']}; }}
QPushButton#sideSearch:focus {{ border: 2px solid {t['accent']}; }}
QPushButton#collapseBtn {{
    background: transparent; border: none; border-radius: {r['sm']}px;
    color: {t['muted']}; padding: 0px;
}}
QPushButton#collapseBtn:hover {{ background: {t['surface_2']}; color: {t['text']}; }}
QPushButton#collapseBtn:focus {{ border: 2px solid {t['accent']}; }}
```

- [ ] **Step 3: Pilule daemon** — dans `QLabel#daemonPill, QPushButton#daemonPill` ajouter `text-align: left;` et `padding: 6px 12px;` (plein large dans le pied de sidebar ; en rail le texte est vide → petit point coloré via le stylesheet dynamique ok/danger).
- [ ] **Step 4: Run** tests design tokens (Task 7) — Expected: `tests/test_design_tokens.py` vert (contraste inchangé : `accent_soft` + `text` déjà validé AA).
- [ ] **Step 5: Commit** `feat(ui): QSS sidebar 2026 — pilules sans bordure, sideSearch, collapseBtn plein large`.

### Task 4: i18n — retirer `sidebar.nav`

**Files:**
- Modify: `pitare/i18n.py` (ligne ~325 FR, ~762 EN)
- Modify: `tests/test_i18n.py` (ligne ~50)

- [ ] **Step 1:** supprimer la ligne `"sidebar.nav": "Navigation",` dans le bloc `fr` ET dans le bloc `en` de `pitare/i18n.py` ; supprimer `"sidebar.nav",` de la liste de clés du test `test_all_ui_strings_are_translated` (`tests/test_i18n.py:50`). Les clés `topbar.search.cta` / `topbar.search.hint` restent (toujours utilisées par le bouton de recherche, désormais dans la sidebar).
- [ ] **Step 2: Run** groupe i18n (Task 7) — Expected: parité fr/en OK ; `grep -rn "sidebar.nav" pitare/ tests/ --include="*.py"` → vide.
- [ ] **Step 3: Commit** `chore(i18n): clé sidebar.nav supprimée (label NAVIGATION retiré de l'UI)`.

### Task 5: Tests

**Files:**
- Create: `tests/test_ui_sidebar.py`
- Modify: `tests/test_ui_tabs.py` (2 tests), `tests/test_ui_dialogs.py` (1 seuil), `tests/test_design_tokens.py` (+1 test)

- [ ] **Step 1: Créer `tests/test_ui_sidebar.py`** :

```python
"""Refonte sidebar 2026-12-13 : identité unique (titlebar), recherche + daemon
hébergés dans la sidebar, nav en pilules, rail compact propre."""

from PySide6.QtWidgets import QLabel, QPushButton

from pitare.i18n import tr
from pitare.ui.sidebar import NavSidebar


def _sidebar(**kw):
    sb = NavSidebar(tr, "dark", **kw)
    sb.resize(224, 600)
    sb.show()
    return sb


def test_no_brand_no_section_label_in_sidebar(app):
    sb = _sidebar()
    assert sb.findChild(QLabel, "logo") is None        # plus de doublon avec la titlebar
    assert sb.findChild(QLabel, "appName") is None
    assert sb.findChild(QLabel, "sectionLabel") is None  # label « NAVIGATION » supprimé
    sb.close()


def test_search_and_daemon_hosted_in_sidebar(app):
    search = QPushButton(tr("topbar.search.cta"))
    search.setObjectName("sideSearch")
    daemon = QPushButton("daemon vX · 1/2")
    daemon.setObjectName("daemonPill")
    sb = _sidebar(search_btn=search, daemon_btn=daemon)
    assert search.parent() is sb
    assert daemon.parent() is sb
    assert sb.search_btn is search
    assert sb.daemon_btn is daemon
    sb.close()


def test_rail_compacts_search_and_daemon(app):
    search = QPushButton(tr("topbar.search.cta"))
    daemon = QPushButton("")
    sb = _sidebar(search_btn=search, daemon_btn=daemon)
    sb.set_daemon_text("daemon v0.4.1 · 80/85")
    assert daemon.text() == "daemon v0.4.1 · 80/85"    # déplié : texte affiché
    sb.set_collapsed(True)
    assert sb.width() == 64
    assert search.text() == ""                         # rail : icône seule
    assert daemon.text() == ""                          # rail : point coloré seul
    assert sb.collapse_btn.toolTip() == tr("sidebar.expand")
    sb.set_collapsed(False)
    assert search.text() == tr("topbar.search.cta")     # retour déplié
    assert daemon.text() == "daemon v0.4.1 · 80/85"
    sb.close()


def test_collapse_button_is_full_width_footer(app):
    sb = _sidebar()
    assert sb.collapse_btn.parent() is sb
    assert sb.collapse_btn.width() >= 180               # plein large (224 - 2x12 marges)
    sb.close()
```

- [ ] **Step 2: `tests/test_ui_tabs.py`** — réécrire `test_page_title_header_in_content_not_topbar` (~lignes 1089-1104) :

```python
def test_search_and_daemon_live_in_sidebar_not_topbar(app):
    """Refonte sidebar 2026-12-13 : plus de topbar ; recherche et pastille daemon
    sont dans la sidebar, le header de page reste dans le content_side."""
    from PySide6.QtWidgets import QLabel, QWidget

    window = _make_main_window()
    assert window.findChild(QWidget, "topBar") is None      # topbar supprimée
    assert window.findChildren(QLabel, "logo") == []        # plus de doublon de brand
    assert window.search_btn.parent() is window.sidebar
    assert window.daemon_label.parent() is window.sidebar
    title = window.findChild(QLabel, "pageTitle")
    assert title is not None
    assert title.parent() is window.content_side
    _close_window(window)
```

et dans `test_on_section_updates_content_header` (~1107-1124) remplacer `topbar = window.findChild(QWidget, "topBar")` + `assert window.page_title.parent() is not topbar` par `assert window.page_title.parent() is window.content_side`.

- [ ] **Step 3: `tests/test_ui_dialogs.py`** — dans `test_sidebar_scrollbar_appears_when_window_too_short` remplacer `sb.resize(224, 240)` par `sb.resize(224, 150)` (le header a fondu : brand + label supprimés, 240 px ne provoquait plus de scrollbar) ; le test `test_sidebar_no_scrollbar_when_everything_fits` à `resize(224, 500)` reste valide.
- [ ] **Step 4: `tests/test_design_tokens.py`** — ajouter :

```python
def test_sidebar_nav_items_have_no_border_left():
    """Refonte sidebar : les items de nav sont des pilules, plus de border-left (look daté)."""
    import pathlib
    src = pathlib.Path(__file__).resolve().parent.parent / "pitare" / "ui" / "theme.py"
    texte = src.read_text(encoding="utf-8")
    bloc = texte.split("QListWidget#sidebarList::item")[1].split("QLabel#navBadge")[0]
    assert "border-left" not in bloc
    qss = stylesheet("dark")
    assert "QWidget#sidebar" in qss          # le conteneur peint le rail
    assert "QListWidget#sidebarList" in qss  # la liste est transparente
```

- [ ] **Step 5: Run** les 4 fichiers en chunk background (Task 7) — Expected: tous verts, y compris `tests/test_ui_shortcuts.py` (daemon_label.text() inchangé en déplié).
- [ ] **Step 6: Commit** `test(ui): refonte sidebar — pas de doublon brand, recherche+daemon dans la sidebar, rail compact`.

### Task 6: Docs + captures

**Files:**
- Modify: `CHANGELOG.md` (entrée « Interface » : sidebar refondue — identité unique titlebar, recherche + daemon dans la sidebar, nav en pilules, rail 64 px propre, topbar supprimée (+~60 px de hauteur contenu))
- Modify: `docs/DESIGN.md` (section sidebar : nouvelle structure haut/recherche, centre/pilules, bas/daemon+repli)
- Regenerate: `docs/screenshots/*.png`

- [ ] **Step 1:** éditer CHANGELOG + DESIGN.md (heredoc py, CRLF).
- [ ] **Step 2: Captures** (background, ne jamais tuer de process python globalement) :

```bash
cd /c/Users/hz230/dev/Pitare && QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts PYTHONPATH=/c/Users/hz230/dev/Pitare nohup py -3.12 scripts/capture_screenshots.py > C:\Users\hz230\.vibe\tmp\captures_sidebar.log 2>&1 &
```

Expected: log sans erreur, `docs/screenshots/*.png` régénérés (`git status --porcelain docs/screenshots` non vide).
- [ ] **Step 3: Commit** `docs: CHANGELOG + DESIGN.md + captures sidebar 2026-12-13`.

### Task 7: Vérification globale, rebuild, push

- [ ] **Step 1: Tests chunkés background** (runner existant `C:\Users\hz230\.vibe\tmp\run_fix1_tests.py`, logs `C:\Users\hz230\.vibe\tmp\fixN-g*.log`) — Expected: chaque groupe termine par « N passed », 0 failed. Groupes concernés : ui_tabs, ui_dialogs, ui_sidebar, i18n, design_tokens, ui_shortcuts.
- [ ] **Step 2: Rebuild unique** (background nohup, log dans `C:\Users\hz230\.vibe\tmp\`) :

```bash
cd /c/Users/hz230/dev/Pitare && nohup py -3.12 scripts/rebuild_all.py > C:\Users\hz230\.vibe\tmp\rebuild_sidebar.log 2>&1 &
```

Expected: verdict « TOUT EST VERT » (kill → daemon CI → PyInstaller → smoke 12 s → curl `http://127.0.0.1:65220/api/movies/discover` → 6 groupes de tests).
- [ ] **Step 3: Commit final + push** (push autorisé sans redemander) :

```bash
git add -A && git commit -m "feat(ui): sidebar 2026 — identité unique, recherche+daemon dans la sidebar, nav en pilules, rail propre

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>" && git push
```

---

## Self-review (checklist de l'auteur)

- **Spec coverage:** doublon logo → Task 1 (brand supprimé) + test `findChildren(QLabel, "logo") == []` ; fond noir menu → Task 3 (liste transparente, conteneur peint le rail) ; label NAVIGATION → Tasks 1+4 ; repli mal placé + rail moche → Tasks 1+3 (bouton plein large centré, rail = icônes + point daemon) ; recherche + daemon dans la sidebar → Task 2 (+~60 px de hauteur contenu, topbar supprimée). ✅
- **Placeholders:** aucun — chaque étape contient le code exact ou la commande exacte. ✅
- **Cohérence des noms:** `NavSidebar(tr, theme, collapsed, on_toggle, search_btn=, daemon_btn=)` (Task 1) appelé exactement ainsi en Task 2 ; `set_daemon_text` appelé dans `_on_health_done` (Task 2) ; objectNames `sidebar` (conteneur), `sidebarList`, `sideSearch`, `daemonPill`, `collapseBtn`, `navBadge` cohérents entre Tasks 1, 2, 3 et 5 ; `stylesheet()` est le vrai nom du builder QSS (`theme.py:530`). ✅
- **Pièges connus adressés:** `QListWidget:focus` (classe) perd contre `QListWidget#sidebarList` (id) → `border: none` explicite quand même ; test scrollbar à 240 px cassé par la réduction du header → seuil passé à 150 px ; `test_i18n.py` référence `sidebar.nav` → clé retirée du test aussi ; CRLF : édition via heredoc `py -3.12` + normalisation CRLF ; tests/captures UNIQUEMENT en background chunkés.
