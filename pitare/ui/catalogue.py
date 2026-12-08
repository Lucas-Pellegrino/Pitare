"""Onglet Catalogue : exploration par categories de sources libres de droits."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..config import default_config_dir
from ..daemon.client import DaemonError, ElementumClient, TorrentResult
from .thumbnails import CARD_SIZE, ThumbnailLoader

CATEGORIES = [
    ("Films - Tendances", "popular movies", "movie"),
    ("Films - Domaine public", "public domain movie", "movie"),
    ("Séries TV - Tendances", "popular tv series", "tv"),
    ("Séries TV - Domaine public", "public domain tv series", "tv"),
    ("Émissions TV (shows)", "popular tv shows", "tv"),
    ("Distributions Linux (ISO)", "linux distribution iso", "other"),
    ("Documentaires et Creative Commons", "creative commons documentary", "movie"),
    ("Podcasts Creative Commons", "creative commons podcast", "other"),
]


class CatalogueWidget(QWidget):
    play_requested = Signal(object)

    def __init__(self, client: ElementumClient) -> None:
        super().__init__()
        self.client = client
        self.results: list[TorrentResult] = []
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs")
        self.loader.loaded.connect(self._on_thumbnail)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(splitter)

        from .rows import RowWidget

        self.category_list = QListWidget()
        self.category_list.setMaximumWidth(280)
        for name, _, _ in CATEGORIES:
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 48))
            self.category_list.addItem(item)
            self.category_list.setItemWidget(item, RowWidget(title=name, subtitle="categorie", icon_size=0))
        self.category_list.currentRowChanged.connect(self._on_category)
        splitter.addWidget(self.category_list)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(8, 0, 0, 0)
        self.title_label = QLabel("Choisissez une categorie")
        self.title_label.setObjectName("title")
        right_layout.addWidget(self.title_label)
        self.grid = QListWidget()
        self.grid.setObjectName("cardGrid")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setIconSize(CARD_SIZE)
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setSpacing(16)
        self.grid.setMovement(QListWidget.Movement.Static)
        self.grid.setWordWrap(True)
        self.grid.doubleClicked.connect(self._on_play)
        right_layout.addWidget(self.grid, 1)
        self.status_label = QLabel("")
        self.status_label.setObjectName("status")
        right_layout.addWidget(self.status_label)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)

    def _on_category(self, row: int) -> None:
        if row < 0 or row >= len(CATEGORIES):
            return
        name, query, media_type = CATEGORIES[row]
        self.title_label.setText(name)
        self.status_label.setText(f"Recherche de \u00ab {query} \u00bb...")
        try:
            self.results = self.client.search(query, media_type)
        except DaemonError as exc:
            self.status_label.setText(f"Erreur daemon : {exc}")
            return
        self.grid.clear()
        self.status_label.setText(f"{len(self.results)} resultat(s)")
        from .thumbnails import compose_card, placeholder_pixmap

        for r in self.results:
            item = QListWidgetItem()
            item.setText("")
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            self.grid.addItem(item)
            item.setIcon(compose_card(placeholder_pixmap(r.title), r.title, r.quality))
            url = r.extra.get("image") or r.extra.get("poster") or r.extra.get("cover")
            self.loader.request(r.uri or r.title, url, r.title)

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        from .thumbnails import compose_card

        for i in range(self.grid.count()):
            item = self.grid.item(i)
            result = item.data(Qt.ItemDataRole.UserRole)
            item_key = result.uri or result.title
            if item_key == key:
                item.setIcon(compose_card(pix, result.title, result.quality))

    def _on_play(self) -> None:
        item = self.grid.currentItem()
        if item is not None:
            self.play_requested.emit(item.data(Qt.ItemDataRole.UserRole))
