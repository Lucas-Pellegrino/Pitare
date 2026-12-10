"""Barre latérale Nocturne : logo pastille, navigation à icônes SVG, pied de page."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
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
]


class NavSidebar(QWidget):
    section_changed = Signal(int)
    settings_requested = Signal()

    def __init__(self, tr, theme: str = "dark") -> None:
        super().__init__()
        self.setObjectName("sidebar")
        self.setFixedWidth(224)
        self.tr = tr
        self._theme = theme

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
        name = QLabel(tr("app.title"))
        name.setObjectName("appName")
        brand.addWidget(name)
        brand.addStretch(1)
        layout.addLayout(brand)
        layout.addSpacing(8)

        nav_label = QLabel(tr("sidebar.nav"))
        nav_label.setObjectName("sectionLabel")
        nav_label.setContentsMargins(16, 0, 16, 0)
        layout.addWidget(nav_label)

        self.list = QListWidget()
        self.list.setObjectName("sidebar")
        self.list.setIconSize(QSize(18, 18))
        self.list.setSpacing(2)
        # pas de barre de scroll tant que tout tient ; elle apparait si la fenetre est trop courte
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._nav_items = []
        for key, icon_name in NAV:
            item = QListWidgetItem(tr(key))
            item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.list.addItem(item)
            self._nav_items.append((item, icon_name))
        self.list.currentRowChanged.connect(self.section_changed)
        self.list.currentRowChanged.connect(lambda _row: self._refresh_icons())
        layout.addWidget(self.list, 1)  # la liste prend tout l'espace libre restant
        self._refresh_icons()

        foot = QHBoxLayout()
        foot.setContentsMargins(16, 0, 16, 0)
        foot.addStretch(1)
        gear = QPushButton(tr("sidebar.settings"))
        gear.setObjectName("ghost")
        gear.setIcon(icons.icon("settings", 16, tokens(theme)["muted"]))
        gear.setToolTip(tr("sidebar.settings"))
        gear.clicked.connect(self.settings_requested)
        foot.addWidget(gear)
        layout.addLayout(foot)

        self.list.setCurrentRow(0)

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

    def set_current(self, row: int) -> None:
        self.list.setCurrentRow(row)

    def retranslate(self, tr) -> None:
        self.tr = tr
        for item, (key, _icon) in zip(self._nav_items, NAV):
            item.setText(tr(key))
