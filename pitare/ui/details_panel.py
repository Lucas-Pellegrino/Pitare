"""Panneau de droite : details du resultat selectionne (poster, meta, actions)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..daemon.client import TorrentResult
from ..i18n import tr
from ..media import format_size
from .thumbnails import CARD_SIZE, placeholder_pixmap

QUALITY_COLORS = {"4k": "#8e5bd6", "2160p": "#8e5bd6", "1080p": "#5b8def", "720p": "#3fae6a", "iso": "#b08a3e"}


class DetailsPanel(QWidget):
    play_clicked = Signal(object)
    queue_clicked = Signal(object)
    favorite_toggled = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._chips = []
        self.setObjectName("detailsPanel")
        self.setMinimumWidth(280)
        self.setMaximumWidth(340)
        self.result: TorrentResult | None = None
        self.is_favorite = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(8)

        self.poster = QLabel()
        self.poster.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster.setFixedHeight(300)
        layout.addWidget(self.poster)

        self.title_label = QLabel("")
        self.title_label.setObjectName("title")
        self.title_label.setWordWrap(True)
        layout.addWidget(self.title_label)

        self.chips_row = QHBoxLayout()
        self.chips_row.setSpacing(6)
        layout.addLayout(self.chips_row)
        self.meta_label = QLabel("")
        self.meta_label.setObjectName("subtitle")
        self.meta_label.setWordWrap(True)
        layout.addWidget(self.meta_label)
        self.synopsis = QLabel("")
        self.synopsis.setObjectName("subtitle")
        self.synopsis.setWordWrap(True)
        layout.addWidget(self.synopsis)

        self.play_btn = QPushButton(tr("play"))
        self.play_btn.clicked.connect(lambda: self.result and self.play_clicked.emit(self.result))
        layout.addWidget(self.play_btn)
        btn_row = QHBoxLayout()
        self.queue_btn = QPushButton(tr("queue.add"))
        self.queue_btn.setObjectName("secondary")
        self.queue_btn.clicked.connect(lambda: self.result and self.queue_clicked.emit(self.result))
        self.fav_btn = QPushButton(tr("favorite.add"))
        self.fav_btn.setObjectName("secondary")
        self.fav_btn.clicked.connect(self._on_fav)
        btn_row.addWidget(self.queue_btn)
        btn_row.addWidget(self.fav_btn)
        layout.addLayout(btn_row)

        self.placeholder = QLabel("Selectionnez un resultat\npour voir ses details.")
        self.placeholder.setObjectName("placeholder")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setWordWrap(True)
        layout.addWidget(self.placeholder)
        layout.addStretch(1)
        self.clear()

    def _on_fav(self) -> None:
        if self.result:
            self.favorite_toggled.emit(self.result)

    def set_result(self, result: TorrentResult | None, is_favorite: bool = False, progress: float = 0.0) -> None:
        self.result = result
        self.is_favorite = is_favorite
        if result is None:
            self.clear()
            return
        self.title_label.setText(result.title)
        for chip in self._chips:
            chip.deleteLater()
        self._chips = []
        for text in [result.quality or "?", format_size(result.size), f"{result.seeders} seeders", result.source]:
            if not text:
                continue
            chip = QLabel(text)
            chip.setObjectName("chip")
            self.chips_row.addWidget(chip)
            self._chips.append(chip)
        meta = ""
        if progress > 0:
            meta = f"{tr('resume')} : {progress * 100:.0f}%"
        self.meta_label.setText(meta)
        self.synopsis.setText(f"{result.source} - torrent")
        self.poster.setPixmap(placeholder_pixmap(result.title).scaledToHeight(300, Qt.TransformationMode.SmoothTransformation))
        self.fav_btn.setText(tr("favorite.remove") if is_favorite else tr("favorite.add"))
        self.placeholder.setVisible(False)
        self.play_btn.setEnabled(True)
        self.queue_btn.setEnabled(True)
        self.fav_btn.setEnabled(True)
        self.setVisible(True)

    def clear(self) -> None:
        self.result = None
        self.title_label.setText("")
        self.meta_label.setText("")
        self.synopsis.setText("")
        self.poster.clear()
        self.placeholder.setVisible(True)
        self.play_btn.setEnabled(False)
        self.queue_btn.setEnabled(False)
        self.fav_btn.setEnabled(False)
