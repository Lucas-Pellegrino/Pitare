"""Onglet Anime : catalogue AniList en grille de cards.

Chaque entree est resolue en tmdb_id via le daemon TMDB (cache disque) pour
etre ouverte dans la MediaDetailPage partagee ; sans match TMDB, la fiche
utilise la recherche torrent texte (voir media_detail_page).
"""

from __future__ import annotations

import datetime
import logging
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..anime import AniListError, TmdbResolver, anime_to_result, list_anime, search_anime
from ..config import default_config_dir
from ..daemon.client import ElementumClient
from ..i18n import tr
from .thumbnails import CARD_SIZE, ThumbnailLoader, compose_card, placeholder_pixmap

log = logging.getLogger(__name__)

PAGE_SIZE = 24

LISTS = [
    ("anime.list.popular", {"sort": "POPULARITY_DESC"}),
    ("anime.list.trending", {"sort": "TRENDING_DESC"}),
    ("anime.list.season", {"sort": "POPULARITY_DESC", "current_season": True}),
    ("anime.list.top", {"sort": "SCORE_DESC"}),
]

_SEASON_BY_MONTH = {
    1: "WINTER", 2: "WINTER", 3: "SPRING", 4: "SPRING", 5: "SPRING",
    6: "SUMMER", 7: "SUMMER", 8: "SUMMER", 9: "FALL", 10: "FALL", 11: "FALL", 12: "WINTER",
}


def _current_season() -> tuple[int, str]:
    now = datetime.date.today()
    season = _SEASON_BY_MONTH[now.month]
    # janvier-fevrier = hiver de l'annee en cours ; decembre = hiver de l'annee suivante
    year = now.year + 1 if now.month == 12 else now.year
    return year, season


class _FetchWorker(QThread):
    """Chargement AniList dans un thread : l'UI ne doit pas geler."""

    done = Signal(list)
    failed = Signal(str)

    def __init__(self, fn) -> None:
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self._fn())
        except Exception as exc:  # toute erreur -> failed (sinon l'UI reste bloquee sur "Chargement...")
            if not isinstance(exc, AniListError):
                log.exception("fetch anime")
            self.failed.emit(str(exc))


class AnimeTab(QWidget):
    open_media = Signal(object)  # fiche anime -> page detail partagee de MainWindow

    def __init__(self, client: ElementumClient, cache_dir=None) -> None:
        super().__init__()
        self.client = client
        cache_dir = Path(cache_dir) if cache_dir else default_config_dir() / "anime"
        self.resolver = TmdbResolver(client, cache_dir / "tmdb_cache.json")
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs")
        self.loader.loaded.connect(self._on_thumbnail)
        self._thumb_items: dict[str, object] = {}  # cle vignette -> item de la grille (O(1))
        self.entries: list = []
        self.page = 0
        self._worker: _FetchWorker | None = None
        self.destroyed.connect(self.stop)  # jamais de QThread detruit en vol (abort du process)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.list_filter = QComboBox()
        self.list_filter.addItems([tr(key) for key, _ in LISTS])
        self.list_filter.currentIndexChanged.connect(self.reload)
        bar.addWidget(self.list_filter)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(tr("anime.search.placeholder"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMaximumWidth(280)
        self.search_edit.returnPressed.connect(self._on_search)
        bar.addWidget(self.search_edit)
        bar.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("subtitle")
        bar.addWidget(self.count_label)
        layout.addLayout(bar)

        self.grid = QListWidget()
        self.grid.setObjectName("cardGrid")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # la grille s'ajuste en largeur
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setIconSize(CARD_SIZE)
        self.grid.setSpacing(16)
        self.grid.setWordWrap(True)
        self.grid.clicked.connect(self._on_open)
        layout.addWidget(self.grid, 1)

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
        layout.addLayout(pager)

        self.status_label = QLabel("")
        self.status_label.setObjectName("subtitle")
        layout.addWidget(self.status_label)

        self.reload()

    def stop(self) -> None:
        """Arrete le worker en cours (appele a la fermeture de la fenetre :
        un QThread detruit en vol fait avorter le process)."""
        worker, self._worker = self._worker, None
        if worker is None:
            return
        try:
            worker.done.disconnect(self._on_loaded)
            worker.failed.disconnect(self._on_failed)
        except (TypeError, RuntimeError):
            pass
        if worker.isRunning():
            worker.terminate()
            worker.wait(2000)

    def reload(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self.page = 0
        _, kwargs = LISTS[self.list_filter.currentIndex()]
        kwargs = dict(kwargs)
        if kwargs.pop("current_season", False):
            year, season = _current_season()
            kwargs["season_year"] = year
            kwargs["season"] = season
        self.status_label.setText(tr("anime.loading"))
        self._start(lambda: list_anime(page=1, per_page=100, **kwargs))

    def _on_search(self) -> None:
        text = self.search_edit.text().strip()
        if not text or (self._worker is not None and self._worker.isRunning()):
            return
        self.page = 0
        self.status_label.setText(tr("anime.loading"))
        self._start(lambda: search_anime(text, page=1, per_page=50))

    def _start(self, fn) -> None:
        worker = _FetchWorker(fn)
        worker.done.connect(self._on_loaded)
        worker.failed.connect(self._on_failed)
        self._worker = worker
        worker.start()

    def _release_worker(self) -> None:
        """Lache la reference du worker en attendant la fin reelle du thread
        (sinon le GC detruit le QThread en cours -> abort du process)."""
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.wait(2000)

    def _on_loaded(self, entries: list) -> None:
        self._release_worker()
        self.entries = entries
        self._render_page()

    def _on_failed(self, message: str) -> None:
        self._release_worker()
        self.entries = []
        self.status_label.setText(tr("anime.error").format(exc=message))
        self._render_page()

    def _render_page(self) -> None:
        items = self.entries
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.page = min(self.page, pages - 1)
        self.grid.clear()
        self._thumb_items.clear()
        for e in items[self.page * PAGE_SIZE:(self.page + 1) * PAGE_SIZE]:
            tmdb_id = self.resolver.resolve(e)
            r = anime_to_result(e, tmdb_id)
            item = QListWidgetItem()
            item.setSizeHint(CARD_SIZE + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip(r.title)
            self.grid.addItem(item)
            self._thumb_items[r.title] = item
            item.setIcon(compose_card(placeholder_pixmap(r.title), r.title, ""))
            if e.cover:
                self.loader.request(r.title, e.cover, r.title)
        self.page_label.setText(tr("pager.page").format(cur=self.page + 1, total=pages))
        self.prev_btn.setEnabled(self.page > 0)
        self.next_btn.setEnabled(self.page < pages - 1)
        self.status_label.setText(tr("anime.count").format(n=len(items)))
        self.count_label.setText(tr("anime.count").format(n=len(items)))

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
        if result is not None:
            self.open_media.emit(result)

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        item = self._thumb_items.get(key)
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        item.setIcon(compose_card(pix, result.title, result.quality))
