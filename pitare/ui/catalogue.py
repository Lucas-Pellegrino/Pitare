"""Onglet Catalogue v2 : hero + rangées horizontales de cartes par section."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..config import default_config_dir
from ..daemon.client import DaemonError, ElementumClient, TorrentResult
from .thumbnails import CARD_SIZE, ThumbnailLoader, compose_card, placeholder_pixmap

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

HERO_HEIGHT = 260


class HeroBanner(QWidget):
    play_clicked = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(HERO_HEIGHT)
        self.setObjectName("hero")
        self.result: TorrentResult | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        text_col = QVBoxLayout()
        text_col.setSpacing(6)
        self.hero_title = QLabel("Catalogue")
        self.hero_title.setObjectName("pageTitle")
        self.hero_title.setStyleSheet("color: #ffffff;")
        text_col.addWidget(self.hero_title)
        self.hero_meta = QLabel("")
        self.hero_meta.setObjectName("subtitle")
        self.hero_meta.setStyleSheet("color: #c9cedb;")
        text_col.addWidget(self.hero_meta)
        self.play_btn = QPushButton("\u25B6  Lire")
        self.play_btn.setMaximumWidth(140)
        self.play_btn.clicked.connect(lambda: self.result and self.play_clicked.emit(self.result))
        text_col.addWidget(self.play_btn)
        text_col.addStretch(1)
        layout.addLayout(text_col, 1)

    def set_result(self, result: TorrentResult | None, count: int) -> None:
        from .thumbnails import placeholder_pixmap
        if result is not None:
            bg = placeholder_pixmap(result.title, QSize(1200, HERO_HEIGHT))
            self.setStyleSheet(
                "QWidget#hero { background-image: url('%s'); background-repeat: no-repeat; background-position: center; }"
                % self._pix_to_temp(bg)
            )
        self.result = result
        if result is None:
            self.hero_title.setText("Catalogue")
            self.hero_meta.setText(f"{count} titres disponibles")
            self.play_btn.setVisible(False)
            return
        self.hero_title.setText(result.title)
        self.hero_meta.setText(f"{result.quality} - {result.source} - {result.seeders} seeders")
        self.play_btn.setVisible(True)

    def _pix_to_temp(self, pix) -> str:
        import tempfile, os
        path = os.path.join(tempfile.gettempdir(), "pitare_hero.png")
        pix.save(path)
        return path


class CardRow(QWidget):
    play_requested = Signal(object)

    def __init__(self, title: str, client: ElementumClient, loader: ThumbnailLoader) -> None:
        super().__init__()
        self.client = client
        self.loader = loader
        self.results: list[TorrentResult] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        header = QHBoxLayout()
        self.title_label = QLabel(title)
        self.title_label.setObjectName("sectionLabel")
        self.title_label.setStyleSheet("font-size: 15px; color: #f2f4f8; text-transform: none; letter-spacing: 0;")
        header.addWidget(self.title_label)
        self.count_label = QLabel("")
        self.count_label.setObjectName("subtitle")
        header.addWidget(self.count_label)
        header.addStretch(1)
        layout.addLayout(header)
        self.grid = QListWidget()
        self.grid.setObjectName("cardGrid")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setFlow(QListWidget.Flow.LeftToRight)
        self.grid.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.grid.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.grid.setIconSize(CARD_SIZE)
        self.grid.setSpacing(16)
        self.grid.setFixedHeight(CARD_SIZE.height() + 24)
        self.grid.doubleClicked.connect(self._on_play)
        layout.addWidget(self.grid)

    def load(self, query: str, media_type: str) -> None:
        self.count_label.setText("chargement...")
        try:
            self.results = self.client.search(query, media_type)
        except DaemonError as exc:
            self.count_label.setText(f"erreur: {exc}")
            return
        self.count_label.setText(f"{len(self.results)} titres")
        self.grid.clear()
        for r in self.results:
            item = QListWidgetItem()
            item.setSizeHint(CARD_SIZE + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            self.grid.addItem(item)
            item.setIcon(compose_card(placeholder_pixmap(r.title), r.title, r.quality))
            url = r.extra.get("image") or r.extra.get("poster") or r.extra.get("cover")
            self.loader.request(r.uri or r.title, url, r.title)

    def refresh_icons(self, key: str, pix) -> None:
        if pix is None:
            return
        for i in range(self.grid.count()):
            item = self.grid.item(i)
            result = item.data(Qt.ItemDataRole.UserRole)
            if (result.uri or result.title) == key:
                item.setIcon(compose_card(pix, result.title, result.quality))

    def _on_play(self) -> None:
        item = self.grid.currentItem()
        if item is not None:
            self.play_requested.emit(item.data(Qt.ItemDataRole.UserRole))


class CatalogueWidget(QWidget):
    play_requested = Signal(object)

    def __init__(self, client: ElementumClient) -> None:
        super().__init__()
        self.client = client
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs")
        self.loader.loaded.connect(self._on_thumbnail)
        self.rows: list[CardRow] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.hero = HeroBanner()
        self.hero.play_clicked.connect(self.play_requested)
        layout.addWidget(self.hero)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        content = QWidget()
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(24, 16, 24, 24)
        self.content_layout.setSpacing(24)
        for name, query, media_type in CATEGORIES:
            row = CardRow(name, client, self.loader)
            row.play_requested.connect(self.play_requested)
            self.rows.append(row)
            self.content_layout.addWidget(row)
        self.content_layout.addStretch(1)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        self.status_label = QLabel("")
        self.status_label.setObjectName("subtitle")
        layout.addWidget(self.status_label)

        self.load_all()

    def load_all(self) -> None:
        total = 0
        for row, (name, query, media_type) in zip(self.rows, CATEGORIES):
            row.load(query, media_type)
            total += len(row.results)
        hero_result = self.rows[0].results[0] if self.rows and self.rows[0].results else None
        self.hero.set_result(hero_result, total)
        self.status_label.setText(f"{total} titres au catalogue")

    def _on_thumbnail(self, key: str, pix) -> None:
        for row in self.rows:
            row.refresh_icons(key, pix)
