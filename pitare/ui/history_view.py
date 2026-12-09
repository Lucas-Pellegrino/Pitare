"""Vue Historique : trois onglets — Reprendre, Favoris, Vus."""


from __future__ import annotations

import re

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..library import Library
from ..media import format_duration

_TAB_KEYS = ("resume", "favorites", "watched")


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

        self.tabs = QTabWidget()
        self.lists: dict[str, QListWidget] = {}
        for key in _TAB_KEYS:
            lst = QListWidget()
            lst.doubleClicked.connect(self._on_play)
            self.lists[key] = lst
            self.tabs.addTab(lst, tr(f"history.tab.{key}"))
        self.tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self.tabs, 1)

        from . import icons as ui_icons
        from .empty_state import ICON_COLOR

        self.empty_wrap = QWidget()
        ew = QVBoxLayout(self.empty_wrap)
        ew.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ew.setSpacing(8)
        eic = QLabel()
        eic.setPixmap(ui_icons.pixmap("clock", 48, ICON_COLOR))
        eic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ew.addWidget(eic)
        self.empty_label = QLabel(tr("history.empty"))
        self.empty_label.setObjectName("empty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ew.addWidget(self.empty_label)
        layout.addWidget(self.empty_wrap, 1)

        btn_row = QHBoxLayout()
        self.refresh_btn = QPushButton(tr("history.refresh"))
        self.play_btn = QPushButton(tr("resume"))
        self.action_btn = QPushButton("")
        for b in (self.refresh_btn, self.play_btn, self.action_btn):
            b.setObjectName("secondary")
            btn_row.addWidget(b)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)
        self.refresh_btn.clicked.connect(self.refresh)
        self.play_btn.clicked.connect(self._on_play)
        self.action_btn.clicked.connect(self._on_action)

        self.refresh()

    # --- contenu -------------------------------------------------------------

    @staticmethod
    def _norm_title(title: str) -> str:
        t = (title or "").lower()
        t = re.sub(r"\.(mkv|mp4|avi|webm|m4v|ts)$", "", t)
        return re.sub(r"[^a-z0-9]+", " ", t).strip()

    def _dedup(self, entries: list[dict]) -> list[dict]:
        """Dedoublonne par titre normalise : garde l'entree la plus recente
        (history() est triee par updated desc)."""
        seen: dict[str, dict] = {}
        for e in entries:
            key = self._norm_title(e.get("title") or e.get("uri", ""))
            if key and key not in seen:
                seen[key] = e
        return list(seen.values())

    def _entries(self) -> dict[str, list[dict]]:
        hist = self.library.history()
        return {
            # 'Reprendre' = lecture commencée (progress > 0) et non vue
            "resume": self._dedup([e for e in hist if not self.library.is_watched(e["uri"]) and float(e.get("progress") or 0) > 0]),
            "favorites": self._dedup(self.library.favorites()),
            "watched": self._dedup([e for e in hist if self.library.is_watched(e["uri"])]),
        }

    def refresh(self) -> None:
        from .rows import RowWidget
        from .thumbnails import placeholder_pixmap

        entries = self._entries()
        for key, lst in self.lists.items():
            lst.clear()
            for entry in entries[key]:
                item = QListWidgetItem()
                item.setSizeHint(QSize(0, 56))
                item.setData(Qt.ItemDataRole.UserRole, entry)
                lst.addItem(item)
                lst.setItemWidget(item, self._make_row(key, entry, RowWidget, placeholder_pixmap))
        has = any(entries.values())
        self.empty_wrap.setVisible(not has)
        self.tabs.setVisible(has)
        self._on_tab_changed()

    def _make_row(self, key: str, entry: dict, RowWidget, placeholder_pixmap):
        prog = float(entry.get("progress", 0))
        dur = float(entry.get("duration") or 0)
        subtitle = ""
        if key == "resume":
            if dur > 0 and 0 < prog < 1:
                meta = f"{tr('history.resume_at')} {format_duration(prog * dur)} / {format_duration(dur)}"
            else:
                meta = f"{prog * 100:.0f}%"
        else:
            meta = ""
        flags = []
        if self.library.is_watched(entry["uri"]):
            flags.append(tr("history.flag.watched"))
        if self.library.is_favorite(entry["uri"]):
            flags.append(tr("history.flag.favorite"))
        if flags:
            subtitle = " · ".join(flags)
        return RowWidget(
            title=entry.get("title", entry["uri"]),
            subtitle=subtitle,
            meta=meta,
            icon=placeholder_pixmap(entry.get("title", "?"), QSize(44, 44)),
        )

    # --- actions ---------------------------------------------------------------

    def _current_key(self) -> str:
        return _TAB_KEYS[self.tabs.currentIndex()]

    def _current(self) -> dict | None:
        item = self.lists[self._current_key()].currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _on_play(self) -> None:
        entry = self._current()
        if entry:
            self.play_requested.emit(entry)

    def _on_tab_changed(self) -> None:
        key = self._current_key()
        if key == "favorites":
            self.action_btn.setText(tr("history.action.remove_fav"))
        elif key == "watched":
            self.action_btn.setText(tr("history.action.mark_unwatched"))
        else:
            self.action_btn.setText(tr("watched.mark"))

    def _on_action(self) -> None:
        entry = self._current()
        if not entry:
            return
        key = self._current_key()
        if key == "favorites":
            self.library.remove_favorite(entry["uri"])
        elif key == "watched":
            self.library.mark_unwatched(entry["uri"])
        else:
            self.library.mark_watched(entry["uri"])
        self.refresh()
