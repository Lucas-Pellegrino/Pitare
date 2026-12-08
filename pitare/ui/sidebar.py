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
        self.setObjectName("sidebar")
        self.setFixedWidth(64)
        self.setIconSize(self.sizeHint() if False else __import__("PySide6.QtCore", fromlist=["QSize"]).QSize(24, 24))
        self.tr = tr
        self._items = []
        for key, icon in ENTRIES:
            item = QListWidgetItem(f"{icon}\n{tr(key)}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.addItem(item)
            self._items.append(item)
        self.currentRowChanged.connect(self.section_changed)
        self.setCurrentRow(0)

    def retranslate(self, tr) -> None:
        self.tr = tr
        for item, (key, icon) in zip(self._items, ENTRIES):
            item.setText(f"{icon}\n{tr(key)}")
