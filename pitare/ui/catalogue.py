"""Onglet Catalogue : listes TMDB officielles en grille de cartes (gauche) +
page detail plein ecran MediaDetailPage pour la navigation fiche -> saisons -> episodes -> streams."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QThread, Signal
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
from .thumbnails import CARD_SIZE, ThumbnailLoader, compose_card, placeholder_pixmap

LISTS = [
    ("catalog.list.movies.popular", "movies", "popular"),
    ("catalog.list.movies.top_rated", "movies", "top_rated"),
    ("catalog.list.movies.now_playing", "movies", "now_playing"),
    ("catalog.list.movies.upcoming", "movies", "upcoming"),
    ("catalog.list.shows.popular", "shows", "popular"),
    ("catalog.list.shows.top_rated", "shows", "top_rated"),
    ("catalog.list.shows.on_the_air", "shows", "on_the_air"),
]

PAGE_SIZE = 24


class _ListWorker(QThread):
    """Chargement d'une liste TMDB dans un thread : l'UI ne doit pas geler."""

    done = Signal(list)
    failed = Signal(str)

    def __init__(self, fn) -> None:
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self._fn())
        except DaemonError as exc:
            self.failed.emit(str(exc))


class CatalogueWidget(QWidget):
    play_requested = Signal(object)
    open_media = Signal(object)  # fiche media -> page detail partagee de MainWindow

    def __init__(self, client: ElementumClient) -> None:
        super().__init__()
        self.client = client
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs")
        self.loader.loaded.connect(self._on_thumbnail)
        self._thumb_items: dict[str, object] = {}  # cle vignette -> item de la grille (O(1))
        self.all_results: list[TorrentResult] = []
        self.page = 0
        self._worker: _ListWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addWidget(QLabel(tr("catalog.list")))
        self.list_filter = QComboBox()
        self.list_filter.addItems([tr(key) for key, _, _ in LISTS])
        self.list_filter.currentIndexChanged.connect(self.reload)
        bar.addWidget(self.list_filter)
        self.quality_filter = QComboBox()
        self.quality_filter.addItems([tr("filter.quality.all"), "720p", "1080p", "2160p", "4K"])
        self.quality_filter.currentIndexChanged.connect(self._render_page)
        bar.addWidget(QLabel(tr("filter.quality") + " :"))
        bar.addWidget(self.quality_filter)
        self.sort_order = QComboBox()
        self.sort_order.addItems([tr("filter.sort.relevance"), tr("filter.sort.title"), tr("filter.sort.year")])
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
        self.prev_btn = QPushButton(tr("pager.prev"))
        self.prev_btn.setObjectName("secondary")
        self.next_btn = QPushButton(tr("pager.next"))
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

        self.reload()

    def reload(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self.page = 0
        _, kind, list_name = LISTS[self.list_filter.currentIndex()]
        self.status_label.setText(tr("catalog.loading"))
        self.list_filter.setEnabled(False)
        worker = _ListWorker(lambda: self.client.list(kind, list_name))
        worker.done.connect(self._on_list_done)
        worker.failed.connect(self._on_list_failed)
        self._worker = worker
        worker.start()

    def _on_list_done(self, results: list) -> None:
        self._worker = None
        self.list_filter.setEnabled(True)
        self.all_results = results
        self._render_page()

    def _on_list_failed(self, message: str) -> None:
        self._worker = None
        self.list_filter.setEnabled(True)
        self.all_results = []
        self.status_label.setText(tr("catalog.error").format(exc=message))
        self._render_page()

    def _filtered(self) -> list[TorrentResult]:
        quality = self.quality_filter.currentText()
        items = [r for r in self.all_results if quality == tr("filter.quality.all") or quality.lower() in r.quality.lower()]
        sort = self.sort_order.currentText()
        if sort == tr("filter.sort.title"):
            items.sort(key=lambda r: r.title.lower())
        elif sort == tr("filter.sort.year"):
            items.sort(key=lambda r: (r.extra.get("year") or 0) if isinstance(r.extra, dict) else 0, reverse=True)
        return items

    def _render_page(self) -> None:
        items = self._filtered()
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.page = min(self.page, pages - 1)
        self.grid.clear()
        self._thumb_items.clear()
        for r in items[self.page * PAGE_SIZE : (self.page + 1) * PAGE_SIZE]:
            item = QListWidgetItem()
            item.setSizeHint(CARD_SIZE + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip(r.title)
            self.grid.addItem(item)
            self._thumb_items[r.title] = item
            item.setIcon(compose_card(placeholder_pixmap(r.title), r.title, r.quality))
            url = r.extra.get("poster") or r.extra.get("image") or r.extra.get("backdrop") if isinstance(r.extra, dict) else None
            self.loader.request(r.title, url, r.title)
        self.page_label.setText(tr("pager.page").format(cur=self.page + 1, total=pages))
        self.prev_btn.setEnabled(self.page > 0)
        self.next_btn.setEnabled(self.page < pages - 1)
        self.status_label.setText(tr("catalog.count").format(n=len(items)))
        self.count_label.setText(tr("catalog.count").format(n=len(items)))
        self.list_filter.setEnabled(self._worker is None)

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
            self.open_media.emit(result)  # la page detail appartient a MainWindow

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        item = self._thumb_items.get(key)
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(result, TorrentResult):
            item.setIcon(compose_card(pix, result.title, result.quality))
