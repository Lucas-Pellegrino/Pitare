"""Barre laterale de navigation (style media center)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QListWidget, QListWidgetItem

ENTRIES = [
    ("nav.search", "\U0001F50D"),
    ("nav.catalog", "\U0001F4DA"),
    ("nav.downloads", "\u2B07"),
    ("nav.history", "\u25B6"),
]


class NavSidebar(QListWidget):
    section_changed = Signal(int)

    def __init__(self, tr) -> None:
        super().__init__()
        from PySide6.QtCore import QSize

        self.setObjectName("sidebar")
        self.setFixedWidth(168)
        self.setIconSize(QSize(20, 20))
        self.tr = tr
        self._items = []
        for key, icon in ENTRIES:
            item = QListWidgetItem(f"{icon}  {tr(key)}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.addItem(item)
            self._items.append(item)
        self.currentRowChanged.connect(self.section_changed)
        self.setCurrentRow(0)

    def retranslate(self, tr) -> None:
        self.tr = tr
        for item, (key, icon) in zip(self._items, ENTRIES):
            item.setText(f"{icon}  {tr(key)}")
