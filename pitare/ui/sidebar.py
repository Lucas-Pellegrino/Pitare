"""Barre latérale Nocturne : logo pastille, navigation à icônes SVG, badges compteurs,
rail collapsible (icônes seules + tooltips), pied de page.

R12 (STEPUP lot 3) : bouton de repli -> rail 64 px, labels cachés, tooltips actifs, choix persisté.
R13 : badges compteurs à droite des items (bibliothèque en cours, téléchargements actifs).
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

    section_changed = Signal(int)

    def __init__(self, tr, theme: str = "dark", collapsed: bool = False, on_toggle=None) -> None:
        super().__init__()

        self.setObjectName("sidebar")

        self.tr = tr
        self._theme = theme
        self._on_toggle = on_toggle  # callback persistance (settings.sidebar_collapsed)
        self._badges: dict[int, str] = {}
        self._badge_labels: dict[int, QLabel] = {}

        layout = QVBoxLayout(self)

        layout.setContentsMargins(0, 16, 0, 12)

        layout.setSpacing(8)

        brand = QHBoxLayout()

        brand.setContentsMargins(16, 0, 16, 0)

        brand.setSpacing(10)

        logo = QLabel("P")

        logo.setObjectName("logo")

        logo.setFixedSize(36, 36)

        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)

        brand.addWidget(logo)

        self.name_label = QLabel(tr("app.title"))

        self.name_label.setObjectName("appName")

        brand.addWidget(self.name_label)

        brand.addStretch(1)

        layout.addLayout(brand)

        layout.addSpacing(8)

        self.nav_label = QLabel(tr("sidebar.nav"))

        self.nav_label.setObjectName("sectionLabel")

        self.nav_label.setContentsMargins(16, 0, 16, 0)

        layout.addWidget(self.nav_label)

        self.list = QListWidget()

        self.list.setObjectName("sidebar")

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

        # bouton repli/dépli (rail d'icônes)
        self.collapse_btn = QPushButton()
        self.collapse_btn.setObjectName("secondary")
        self.collapse_btn.setIcon(icons.icon("chevron-left", 16, tokens(theme)["muted"]))
        self.collapse_btn.setToolTip(tr("sidebar.collapse"))
        self.collapse_btn.setFixedSize(36, 28)
        self.collapse_btn.clicked.connect(self.toggle_collapsed)
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(16, 0, 16, 0)
        btn_row.addWidget(self.collapse_btn)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        self._collapsed = False
        self.set_collapsed(collapsed, animate=False)
        self._refresh_icons()

        self.list.setCurrentRow(0)

    # --- rail collapsible (R12) --------------------------------------------------

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, collapsed: bool, animate: bool = True) -> None:
        self._collapsed = collapsed
        w = RAIL_W if collapsed else EXPANDED_W
        self.setFixedWidth(w)
        # la sidebar vit dans un QSplitter : setFixedWidth ne réajuste pas la
        # section courante du splitter (la place reste vide jusqu'au prochain
        # resize de la fenêtre) -> on force la répartition immédiatement.
        sp = self.parentWidget()
        if isinstance(sp, QSplitter):
            QTimer.singleShot(0, lambda: sp.setSizes([w, max(200, sp.width() - w - sp.handleWidth())]))
        self.name_label.setVisible(not collapsed)
        self.nav_label.setVisible(not collapsed)
        self.collapse_btn.setToolTip(self.tr("sidebar.expand") if collapsed else self.tr("sidebar.collapse"))
        self.collapse_btn.setIcon(icons.icon("chevron-right" if collapsed else "chevron-left", 16, tokens(self._theme)["muted"]))
        for item, _icon in self._nav_items:
            # en rail, le texte est masqué (icône seule + tooltip)
            item.setText("" if collapsed else self.tr(NAV[self._nav_items.index((item, _icon))][0]))
        if collapsed:
            for item, _icon in self._nav_items:
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        else:
            for item, _icon in self._nav_items:
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.list.setIconSize(QSize(18, 18))
        self._refresh_icons()
        self._layout_badges()
        if self._on_toggle is not None:
            self._on_toggle(collapsed)

    def is_collapsed(self) -> bool:
        return self._collapsed

    # --- badges (R13) -------------------------------------------------------------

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

    # --- le reste inchangé ---------------------------------------------------------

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
        self.collapse_btn.setIcon(icons.icon("chevron-right" if self._collapsed else "chevron-left", 16, tokens(theme)["muted"]))

    def set_current(self, row: int) -> None:

        self.list.setCurrentRow(row)

    def retranslate(self, tr) -> None:

        self.tr = tr
        for i, (item, _icon) in enumerate(self._nav_items):
            item.setText("" if self._collapsed else tr(NAV[i][0]))
            item.setToolTip(tr(NAV[i][0]))
        self.name_label.setText(self.tr("app.title"))
        self.nav_label.setText(self.tr("sidebar.nav"))
        self.collapse_btn.setToolTip(self.tr("sidebar.expand") if self._collapsed else self.tr("sidebar.collapse"))
