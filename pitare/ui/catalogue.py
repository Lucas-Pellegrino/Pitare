"""Onglet Catalogue v3 : grille simple de cartes + filtres/tri + pagination + fiche au clic."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..config import default_config_dir
from ..daemon.client import DaemonError, ElementumClient, TorrentResult
from ..media import format_size
from .thumbnails import CARD_SIZE, ThumbnailLoader, compose_card, placeholder_pixmap

CATEGORIES = [
    ("Tout", "", ""),
    ("Films", "movie", "movie"),
    ("Séries TV", "tv series", "tv"),
    ("Émissions TV", "tv shows", "tv"),
    ("Domaine public", "public domain", "movie"),
    ("Distributions Linux", "linux distribution iso", "other"),
    ("Creative Commons", "creative commons", "movie"),
]

PAGE_SIZE = 24


class CardDetailDialog(QDialog):
    play_clicked = Signal(object)

    def __init__(self, result: TorrentResult, parent=None) -> None:
        super().__init__(parent)
        self.result = result
        self.setWindowTitle(result.title)
        self.resize(560, 480)
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        poster = QLabel()
        poster.setPixmap(placeholder_pixmap(result.title, QSize(160, 214)))
        poster.setFixedSize(160, 214)
        top.addWidget(poster)
        meta = QVBoxLayout()
        title = QLabel(result.title)
        title.setObjectName("pageTitle")
        title.setWordWrap(True)
        meta.addWidget(title)
        for line in [
            f"Qualite : {result.quality or '-'}",
            f"Taille : {format_size(result.size) or '-'}",
            f"Seeders : {result.seeders}",
            f"Source : {result.source or '-'}",
            f"Type : {result.media_type or '-'}",
        ]:
            lbl = QLabel(line)
            lbl.setObjectName("subtitle")
            meta.addWidget(lbl)
        meta.addStretch(1)
        top.addLayout(meta, 1)
        layout.addLayout(top)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        play = QPushButton("\u25B6  Lire")
        play.clicked.connect(lambda: self.play_clicked.emit(self.result))
        buttons.addButton(play, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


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
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)

        title = QLabel("Catalogue")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.category_filter = QComboBox()
        self.category_filter.addItems([c[0] for c in CATEGORIES])
        self.quality_filter = QComboBox()
        self.quality_filter.addItems(["Toutes qualites", "720p", "1080p", "2160p", "4K"])
        self.sort_order = QComboBox()
        self.sort_order.addItems(["Pertinence", "Seeders", "Taille", "Titre"])
        for combo in (self.category_filter, self.quality_filter, self.sort_order):
            combo.currentIndexChanged.connect(self.reload)
        filters.addWidget(QLabel("Categorie :"))
        filters.addWidget(self.category_filter)
        filters.addWidget(QLabel("Qualite :"))
        filters.addWidget(self.quality_filter)
        filters.addWidget(QLabel("Tri :"))
        filters.addWidget(self.sort_order)
        filters.addStretch(1)
        layout.addLayout(filters)

        self.grid = QListWidget()
        self.grid.setObjectName("cardGrid")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setIconSize(CARD_SIZE)
        self.grid.setSpacing(16)
        self.grid.setWordWrap(True)
        self.grid.clicked.connect(self._on_open_detail)
        layout.addWidget(self.grid, 1)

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
        layout.addLayout(pager)

        self.status_label = QLabel("")
        self.status_label.setObjectName("subtitle")
        layout.addWidget(self.status_label)

        self.reload()

    def reload(self) -> None:
        self.page = 0
        cat_name = self.category_filter.currentText()
        query, media_type = "", ""
        for name, q, t in CATEGORIES:
            if name == cat_name:
                query, media_type = q, t
                break
        self.status_label.setText("Chargement du catalogue...")
        try:
            if query:
                self.all_results = self.client.search(query, media_type or None)
            else:
                self.all_results = []
                for _, q, t in CATEGORIES[1:]:
                    try:
                        self.all_results += self.client.search(q, t or None)
                    except DaemonError:
                        pass
        except DaemonError as exc:
            self.status_label.setText(f"Erreur daemon : {exc}")
            self.all_results = []
        self._render_page()

    def _filtered(self) -> list[TorrentResult]:
        quality = self.quality_filter.currentText()
        items = [r for r in self.all_results if quality == "Toutes qualites" or quality.lower() in r.quality.lower()]
        sort = self.sort_order.currentText()
        if sort == "Seeders":
            items.sort(key=lambda r: r.seeders, reverse=True)
        elif sort == "Taille":
            items.sort(key=lambda r: r.size, reverse=True)
        elif sort == "Titre":
            items.sort(key=lambda r: r.title.lower())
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
            item.setToolTip(f"{r.title} - {r.quality} - {r.seeders} seeders - {r.source}")
            self.grid.addItem(item)
            item.setIcon(compose_card(placeholder_pixmap(r.title), r.title, r.quality))
            url = r.extra.get("image") or r.extra.get("poster") or r.extra.get("cover")
            self.loader.request(r.uri or r.title, url, r.title)
        self.page_label.setText(f"Page {self.page + 1} / {pages}")
        self.prev_btn.setEnabled(self.page > 0)
        self.next_btn.setEnabled(self.page < pages - 1)
        self.status_label.setText(f"{len(items)} titres")

    def _prev_page(self) -> None:
        if self.page > 0:
            self.page -= 1
            self._render_page()

    def _next_page(self) -> None:
        self.page += 1
        self._render_page()

    def _on_open_detail(self) -> None:
        item = self.grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        dialog = CardDetailDialog(result, self)
        dialog.play_clicked.connect(self.play_requested)
        dialog.exec()

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        for i in range(self.grid.count()):
            item = self.grid.item(i)
            result = item.data(Qt.ItemDataRole.UserRole)
            if (result.uri or result.title) == key:
                item.setIcon(compose_card(pix, result.title, result.quality))
