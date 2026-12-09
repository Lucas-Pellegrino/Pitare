"""Vue Historique : lectures recentes, reprise, favoris, vus."""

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

from ..i18n import tr
from ..library import Library


class HistoryView(QWidget):
    play_requested = Signal(object)

    def __init__(self, library: Library) -> None:
        super().__init__()
        self.library = library
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        self.title = QLabel(tr("nav.history"))
        self.title.setObjectName("title")
        layout.addWidget(self.title)
        self.empty_label = QLabel(tr("history.empty"))
        self.empty_label.setObjectName("empty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty_label)
        self.list = QListWidget()
        self.list.doubleClicked.connect(self._on_play)
        layout.addWidget(self.list, 1)
        btn_row = QHBoxLayout()
        self.refresh_btn = QPushButton(tr("history.refresh"))
        self.resume_btn = QPushButton(tr("resume"))
        self.watched_btn = QPushButton(tr("watched.mark"))
        for b in (self.refresh_btn, self.resume_btn, self.watched_btn):
            b.setObjectName("secondary")
            btn_row.addWidget(b)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)
        self.refresh_btn.clicked.connect(self.refresh)
        self.resume_btn.clicked.connect(self._on_play)
        self.watched_btn.clicked.connect(self._on_watched)

    def refresh(self) -> None:
        self.list.clear()
        entries = self.library.history()
        self.list.setVisible(bool(entries))
        self.empty_label.setVisible(not entries)
        from .rows import RowWidget
        from .thumbnails import placeholder_pixmap

        from ..media import format_duration

        for entry in entries:
            prog = float(entry.get("progress", 0))
            dur = float(entry.get("duration") or 0)
            if dur > 0 and 0 < prog < 1:
                meta = f"{tr('history.resume_at')} {format_duration(prog * dur)} / {format_duration(dur)}"
            else:
                meta = f"{prog * 100:.0f}%"
            flags = ("vu " if self.library.is_watched(entry["uri"]) else "") + ("favori" if self.library.is_favorite(entry["uri"]) else "")
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 56))
            item.setData(Qt.ItemDataRole.UserRole, entry)
            row = RowWidget(
                title=entry.get("title", entry["uri"]),
                subtitle=flags.strip() or tr("history.previous"),
                meta=meta,
                icon=placeholder_pixmap(entry.get("title", "?"), QSize(44, 44)),
            )
            self.list.addItem(item)
            self.list.setItemWidget(item, row)

    def _current(self) -> dict | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _on_play(self) -> None:
        entry = self._current()
        if entry:
            self.play_requested.emit(entry)

    def _on_watched(self) -> None:
        entry = self._current()
        if entry:
            if self.library.is_watched(entry["uri"]):
                self.library.mark_unwatched(entry["uri"])
            else:
                self.library.mark_watched(entry["uri"])
            self.refresh()
