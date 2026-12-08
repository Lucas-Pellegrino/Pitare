"""Barre laterale professionnelle : logo, sections, navigation, pied de page."""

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

NAV = [
    ("nav.search", "\U0001F50D"),
    ("nav.catalog", "\U0001F3AC"),
    ("nav.downloads", "\u2B07\uFE0F"),
    ("nav.history", "\U0001F552"),
]


class NavSidebar(QWidget):
    section_changed = Signal(int)
    settings_requested = Signal()

    def __init__(self, tr, daemon_text: str = "") -> None:
        super().__init__()
        self.setObjectName("sidebar")
        self.setFixedWidth(208)
        self.tr = tr

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 16, 0, 12)
        layout.setSpacing(8)

        brand = QHBoxLayout()
        brand.setContentsMargins(16, 0, 16, 0)
        logo = QLabel("P")
        logo.setObjectName("logo")
        brand.addWidget(logo)
        name = QLabel(tr("app.title"))
        name.setObjectName("appName")
        brand.addWidget(name)
        brand.addStretch(1)
        layout.addLayout(brand)
        layout.addSpacing(8)

        self.list = QListWidget()
        self.list.setObjectName("sidebar")
        self.list.setIconSize(QSize(18, 18))
        self.list.setSpacing(2)
        self._nav_items = []
        for key, icon in NAV:
            self._add_section_label(layout, "Navigation")
            item = QListWidgetItem(f"{icon}  {tr(key)}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.list.addItem(item)
            self._nav_items.append(item)
            break
        for key, icon in NAV[1:]:
            item = QListWidgetItem(f"{icon}  {tr(key)}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.list.addItem(item)
            self._nav_items.append(item)
        self.list.currentRowChanged.connect(self.section_changed)
        layout.addWidget(self.list, 1)

        layout.addStretch(1)
        foot = QHBoxLayout()
        foot.setContentsMargins(16, 0, 16, 0)
        self.daemon_pill = QLabel(daemon_text)
        self.daemon_pill.setObjectName("daemonPill")
        foot.addWidget(self.daemon_pill)
        foot.addStretch(1)
        gear = QPushButton("\u2699  Parametres")
        gear.setObjectName("ghost")
        gear.setToolTip("Parametres (port daemon, lecteur, providers...)")
        gear.clicked.connect(self.settings_requested)
        foot.addWidget(gear)
        layout.addLayout(foot)

        self.list.setCurrentRow(0)

    def _add_section_label(self, layout, text) -> None:
        label = QLabel(text)
        label.setObjectName("sectionLabel")
        label.setContentsMargins(16, 0, 16, 0)
        layout.addWidget(label)

    def set_daemon(self, text: str, online: bool) -> None:
        self.daemon_pill.setText(text)
        self.daemon_pill.setStyleSheet(
            f"QLabel#daemonPill {{ background: {'#30a46c' if online else '#e5484d'}; }}"
        )

    def set_current(self, row: int) -> None:
        self.list.setCurrentRow(row)

    def retranslate(self, tr) -> None:
        self.tr = tr
        for item, (key, icon) in zip(self._nav_items, NAV):
            item.setText(f"{icon}  {tr(key)}")
