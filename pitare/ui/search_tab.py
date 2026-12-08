"""Onglet Recherche : recherche TMDB -> grille de cartes (posters) -> page detail plein ecran.

Un QStackedWidget bascule entre la page resultats (grille de cartes avec
vignettes TMDB chargees en async) et la page detail MediaDetailPage :
film -> streams, serie -> saisons -> episodes -> streams. La lecture part
de la page detail (signal play_requested) et est geree par la fenetre
principale.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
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


class SearchTab(QWidget):
    play_requested = Signal(object)  # TorrentResult (stream) emis par la page detail

    def __init__(self, client: ElementumClient) -> None:
        super().__init__()
        self.client = client
        self.results: list[TorrentResult] = []
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs")
        self.loader.loaded.connect(self._on_thumbnail)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)

        # --- page resultats -------------------------------------------------
        results_page = QWidget()
        rlayout = QVBoxLayout(results_page)
        rlayout.setContentsMargins(0, 0, 0, 0)
        rlayout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("search.placeholder"))
        self.search_input.setClearButtonEnabled(True)
        self.search_input.returnPressed.connect(self._on_search)
        bar.addWidget(self.search_input, 1)
        search_btn = QPushButton(tr("search.button"))
        search_btn.clicked.connect(self._on_search)
        bar.addWidget(search_btn)
        self.mode_filter = QComboBox()
        self.mode_filter.addItems([tr("search.mode.tmdb"), tr("search.mode.providers")])
        self.mode_filter.currentIndexChanged.connect(self._on_mode_changed)
        bar.addWidget(self.mode_filter)
        self.type_filter = QComboBox()
        self.type_filter.addItems(["Tous les types", "film", "serie", "tv"])
        self.type_filter.currentIndexChanged.connect(self._on_search)
        bar.addWidget(self.type_filter)
        self.count_label = QLabel("")
        self.count_label.setObjectName("subtitle")
        bar.addWidget(self.count_label)
        rlayout.addLayout(bar)

        self.raw_warning = QLabel(tr("search.raw.warning"))
        self.raw_warning.setObjectName("subtitle")
        self.raw_warning.setWordWrap(True)
        self.raw_warning.setVisible(False)
        rlayout.addWidget(self.raw_warning)

        self.grid = QListWidget()
        self.grid.setObjectName("cardGrid")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setIconSize(CARD_SIZE)
        self.grid.setSpacing(16)
        self.grid.setWordWrap(True)
        self.grid.clicked.connect(self._on_open)
        rlayout.addWidget(self.grid, 1)

        empty_box = QWidget()
        empty_box.setObjectName("emptyBox")
        elayout = QVBoxLayout(empty_box)
        elayout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        elayout.setSpacing(8)
        icon = QLabel("\U0001F50D")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setStyleSheet("font-size: 44px;")
        elayout.addWidget(icon)
        self.empty_label = QLabel(tr("empty"))
        self.empty_label.setObjectName("emptyTitle")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        elayout.addWidget(self.empty_label)
        hint = QLabel("Films, series, emissions...")
        hint.setObjectName("emptyHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        elayout.addWidget(hint)
        rlayout.addWidget(empty_box, 1)
        self.empty_box = empty_box
        self.grid.setVisible(False)

        self.stack.addWidget(results_page)

        # --- page detail ------------------------------------------------------
        self.detail = MediaDetailPage(client)
        self.detail.back_requested.connect(self.show_results)
        self.detail.play_requested.connect(self.play_requested)
        self.stack.addWidget(self.detail)

    def focus_search(self) -> None:
        self.search_input.setFocus()

    def show_results(self) -> None:
        self.stack.setCurrentIndex(0)

    @property
    def raw_mode(self) -> bool:
        return self.mode_filter.currentText() == tr("search.mode.providers")

    def _on_mode_changed(self) -> None:
        raw = self.raw_mode
        self.type_filter.setEnabled(not raw)
        self.raw_warning.setVisible(raw)
        self._on_search()

    def _on_search(self) -> None:
        query = self.search_input.text().strip()
        if not query:
            return
        self.status_text = tr("search.running")
        self.empty_label.setText(self.status_text)
        self.empty_box.setVisible(True)
        self.grid.setVisible(False)
        try:
            if self.raw_mode:
                self.results = self.client.search_torrents(query)
            else:
                media_type = self.type_filter.currentText()
                self.results = self.client.search(
                    query, None if media_type == "Tous les types" else media_type
                )
        except DaemonError as exc:
            self.results = []
            self.empty_label.setText(tr("catalog.error").format(exc=exc))
            self.count_label.setText("")
            return
        self._render()

    def _render(self) -> None:
        self.grid.clear()
        for r in self.results:
            item = QListWidgetItem()
            item.setSizeHint(CARD_SIZE + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip(r.title)
            self.grid.addItem(item)
            if r.uri:  # torrent direct (recherche brute) : chip = qualite
                chip = r.quality or ""
            else:
                year = r.extra.get("year") if isinstance(r.extra, dict) else None
                chip = str(year) if year else (r.media_type or "")
            item.setIcon(compose_card(placeholder_pixmap(r.title), r.title, chip))
            url = r.extra.get("poster") or r.extra.get("image") or r.extra.get("backdrop") if isinstance(r.extra, dict) else None
            self.loader.request(r.title, url, r.title)
        has = bool(self.results)
        self.grid.setVisible(has)
        self.empty_box.setVisible(not has)
        if not has:
            self.empty_label.setText(tr("search.empty_results"))
        self.count_label.setText(tr("search.count").format(n=len(self.results)))

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        for i in range(self.grid.count()):
            item = self.grid.item(i)
            result = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(result, TorrentResult) and result.title == key:
                if result.uri:
                    chip = result.quality or ""
                else:
                    year = result.extra.get("year") if isinstance(result.extra, dict) else None
                    chip = str(year) if year else (result.media_type or "")
                item.setIcon(compose_card(pix, result.title, chip))

    def _on_open(self) -> None:
        item = self.grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(result, TorrentResult):
            return
        if result.uri:  # torrent direct (recherche brute) : lecture immediate
            self.play_requested.emit(result)
            return
        self.detail.show_media(result)
        self.stack.setCurrentIndex(1)
