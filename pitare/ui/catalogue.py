"""Onglet Catalogue : listes TMDB officielles en grille de cartes (gauche) +
page detail plein ecran MediaDetailPage pour la navigation fiche -> saisons -> episodes -> streams."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import default_config_dir
from ..daemon.client import DaemonError, ElementumClient, TorrentResult
from ..i18n import tr
from .media_detail_page import MediaDetailPage
from .thumbnails import CARD_SIZE, ThumbnailLoader, compose_card, placeholder_pixmap

LISTS = [
    ("Films populaires", "movies", "popular"),
    ("Films mieux notes", "movies", "top_rated"),
    ("Films a l'affiche", "movies", "now_playing"),
    ("Films a venir", "movies", "upcoming"),
    ("Series populaires", "shows", "popular"),
    ("Series mieux notees", "shows", "top_rated"),
    ("Series a l'air", "shows", "on_the_air"),
]

PAGE_SIZE = 24


class CatalogueWidget(QWidget):
    play_requested = Signal(object)

    def __init__(self, client: ElementumClient) -> None:
        super().__init__()
        self.client = client
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs")
        self.loader.loaded.connect(self._on_thumbnail)
        self.all_results: list[TorrentResult] = []
        self.page = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addWidget(QLabel(tr("catalog.list")))
        self.list_filter = QComboBox()
        self.list_filter.addItems([name for name, _, _ in LISTS])
        self.list_filter.currentIndexChanged.connect(self.reload)
        bar.addWidget(self.list_filter)
        self.quality_filter = QComboBox()
        self.quality_filter.addItems(["Toutes qualites", "720p", "1080p", "2160p", "4K"])
        self.quality_filter.currentIndexChanged.connect(self._render_page)
        bar.addWidget(QLabel(tr("filter.quality") + " :"))
        bar.addWidget(self.quality_filter)
        self.sort_order = QComboBox()
        self.sort_order.addItems(["Pertinence", "Titre", "Annee"])
        self.sort_order.currentIndexChanged.connect(self._render_page)
        bar.addWidget(QLabel(tr("filter.sort") + " :"))
        bar.addWidget(self.sort_order)
        bar.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("subtitle")
        bar.addWidget(self.count_label)
        layout.addLayout(bar)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)

        left = QWidget()
        llayout = QVBoxLayout(left)
        llayout.setContentsMargins(0, 0, 0, 0)
        llayout.setSpacing(8)
        self.grid = QListWidget()
        self.grid.setObjectName("cardGrid")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setIconSize(CARD_SIZE)
        self.grid.setSpacing(16)
        self.grid.setWordWrap(True)
        self.grid.clicked.connect(self._on_open)
        llayout.addWidget(self.grid, 1)

        pager = QHBoxLayout()
        self.prev_btn = QPushButton("\u25C0  Precedent")
        self.prev_btn.setObjectName("secondary")
        self.next_btn = QPushButton("Suivant  \u25B6")
        self.next_btn.setObjectName("secondary")
        self.page_label = QLabel("")
        self.page_label.setObjectName("subtitle")
        self.prev_btn.clicked.connect(self._prev_page)
        self.next_btn.clicked.connect(self._next_page)
        pager.addStretch(1)
        pager.addWidget(self.prev_btn)
        pager.addWidget(self.page_label)
        pager.addWidget(self.next_btn)
        pager.addStretch(1)
        llayout.addLayout(pager)

        self.status_label = QLabel("")
        self.status_label.setObjectName("subtitle")
        llayout.addWidget(self.status_label)
        self.stack.addWidget(left)

        self.detail = MediaDetailPage(client)
        self.detail.back_requested.connect(self.show_results)
        self.detail.play_requested.connect(self.play_requested)
        self.stack.addWidget(self.detail)

        self.reload()

    def show_results(self) -> None:
        self.stack.setCurrentIndex(0)

    def reload(self) -> None:
        self.page = 0
        _, kind, list_name = LISTS[self.list_filter.currentIndex()]
        self.status_label.setText(tr("catalog.loading"))
        try:
            self.all_results = self.client.list(kind, list_name)
        except DaemonError as exc:
            self.status_label.setText(tr("catalog.error").format(exc=exc))
            self.all_results = []
        self._render_page()

    def _filtered(self) -> list[TorrentResult]:
        quality = self.quality_filter.currentText()
        items = [r for r in self.all_results if quality == "Toutes qualites" or quality.lower() in r.quality.lower()]
        sort = self.sort_order.currentText()
        if sort == "Titre":
            items.sort(key=lambda r: r.title.lower())
        elif sort == "Annee":
            items.sort(key=lambda r: (r.extra.get("year") or 0) if isinstance(r.extra, dict) else 0, reverse=True)
        return items

    def _render_page(self) -> None:
        items = self._filtered()
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.page = min(self.page, pages - 1)
        self.grid.clear()
        for r in items[self.page * PAGE_SIZE : (self.page + 1) * PAGE_SIZE]:
            item = QListWidgetItem()
            item.setSizeHint(CARD_SIZE + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip(r.title)
            self.grid.addItem(item)
            item.setIcon(compose_card(placeholder_pixmap(r.title), r.title, r.quality))
            url = r.extra.get("poster") or r.extra.get("image") or r.extra.get("backdrop") if isinstance(r.extra, dict) else None
            self.loader.request(r.title, url, r.title)
        self.page_label.setText(f"Page {self.page + 1} / {pages}")
        self.prev_btn.setEnabled(self.page > 0)
        self.next_btn.setEnabled(self.page < pages - 1)
        self.status_label.setText(tr("catalog.count").format(n=len(items)))
        self.count_label.setText(tr("catalog.count").format(n=len(items)))

    def _prev_page(self) -> None:
        if self.page > 0:
            self.page -= 1
            self._render_page()

    def _next_page(self) -> None:
        self.page += 1
        self._render_page()

    def _on_open(self) -> None:
        item = self.grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(result, TorrentResult):
            self.detail.show_media(result)
            self.stack.setCurrentIndex(1)

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        for i in range(self.grid.count()):
            item = self.grid.item(i)
            result = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(result, TorrentResult) and result.title == key:
                item.setIcon(compose_card(pix, result.title, result.quality))
