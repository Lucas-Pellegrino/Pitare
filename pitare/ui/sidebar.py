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
    QLineEdit,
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
    search_icon_clicked = Signal()  # rail : clic sur l'icône loupe -> ouvrir la palette

    def __init__(self, tr, theme: str = "dark", collapsed: bool = False, on_toggle=None,
                 search_btn: "QLineEdit | QPushButton | None" = None,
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

        # --- haut : recherche (champ créé par MainWindow) + icône loupe (mode rail) ---
        self.search_btn = search_btn
        self._search_text = ""
        top_row = QHBoxLayout()
        top_row.setContentsMargins(12, 0, 12, 0)
        if self.search_btn is not None:
            if isinstance(self.search_btn, QLineEdit):
                self._search_text = self.search_btn.placeholderText()
            else:
                self._search_text = self.search_btn.text()
            top_row.addWidget(self.search_btn)
        # en mode rail, le champ est remplacé par un bouton icône qui ouvre la palette
        self.search_icon_btn = QPushButton()
        self.search_icon_btn.setObjectName("sideSearchIcon")
        self.search_icon_btn.setIcon(icons.icon("search", 16, tokens(theme)["faint"]))
        self.search_icon_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.search_icon_btn.setToolTip(tr("topbar.search.hint"))
        self.search_icon_btn.setFixedSize(40, 32)
        self.search_icon_btn.clicked.connect(self.search_icon_clicked.emit)
        self.search_icon_btn.setVisible(False)
        top_row.addWidget(self.search_icon_btn)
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
        self.list.itemPressed.connect(self._on_item_pressed)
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
        # recherche : champ en déplié, icône loupe en rail (ouvre la palette)
        if self.search_btn is not None:
            self.search_btn.setVisible(not collapsed)
        self.search_icon_btn.setVisible(collapsed and self.search_btn is not None)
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

    def _on_item_pressed(self, item: QListWidgetItem) -> None:
        # clic sur la section déjà active : currentRowChanged n'émet rien, on réémet
        # pour que la fiche détail se ferme (itemPressed précède le changement de ligne)
        row = self.list.row(item)
        if row == self.list.currentRow():
            self.section_changed.emit(row)

    def set_current(self, row: int) -> None:
        if self.list.currentRow() == row:
            self.section_changed.emit(row)
        else:
            self.list.setCurrentRow(row)

    def retranslate(self, tr) -> None:
        self.tr = tr
        for i, (item, _icon) in enumerate(self._nav_items):
            item.setText("" if self._collapsed else tr(NAV[i][0]))
            item.setToolTip(tr(NAV[i][0]))
        if self.search_btn is not None:
            self._search_text = tr("search.placeholder")
            if isinstance(self.search_btn, QLineEdit):
                self.search_btn.setPlaceholderText(self._search_text)
            else:
                self.search_btn.setText("" if self._collapsed else self._search_text)
            self.search_btn.setToolTip(tr("topbar.search.hint"))
        self.search_icon_btn.setToolTip(tr("topbar.search.hint"))
        self.collapse_btn.setToolTip(tr("sidebar.expand") if self._collapsed else tr("sidebar.collapse"))
