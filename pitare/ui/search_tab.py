"""Onglet Recherche : recherche TMDB -> table de medias (gauche) + MediaDetailPanel (droite).

Au clic sur un media, le panneau de droite navigue : film -> streams,
serie -> saisons -> episodes -> streams. La lecture part du panneau
(signal play_requested) et est geree par la fenetre principale.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..daemon.client import DaemonError, ElementumClient, TorrentResult
from ..i18n import tr
from ..media import format_size
from .media_detail_panel import MediaDetailPanel
from .thumbnails import placeholder_pixmap

HEADERS = ["", "Titre", "Type", "Année", "Note"]


class SearchTab(QWidget):
    play_requested = Signal(object)  # TorrentResult (stream) emis par le panneau

    def __init__(self, client: ElementumClient) -> None:
        super().__init__()
        self.client = client
        self.results: list[TorrentResult] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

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
        self.type_filter = QComboBox()
        self.type_filter.addItems(["Tous les types", "film", "serie", "tv"])
        self.type_filter.currentIndexChanged.connect(self._on_search)
        bar.addWidget(self.type_filter)
        self.count_label = QLabel("")
        self.count_label.setObjectName("subtitle")
        bar.addWidget(self.count_label)
        layout.addLayout(bar)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(splitter, 1)

        left = QWidget()
        llayout = QVBoxLayout(left)
        llayout.setContentsMargins(0, 0, 0, 0)
        llayout.setSpacing(8)
        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 56)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(1, 320)
        for c in (2, 3, 4):
            header.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(c, 80)
        self.table.currentCellChanged.connect(self._on_cell_changed)
        self.table.doubleClicked.connect(self._on_cell_changed)
        llayout.addWidget(self.table, 1)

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
        llayout.addWidget(empty_box, 1)
        self.empty_box = empty_box
        self.table.setVisible(False)
        splitter.addWidget(left)

        self.panel = MediaDetailPanel(client)
        self.panel.play_requested.connect(self.play_requested)
        splitter.addWidget(self.panel)
        splitter.setStretchFactor(0, 1)

    def focus_search(self) -> None:
        self.search_input.setFocus()

    def _on_search(self) -> None:
        query = self.search_input.text().strip()
        if not query:
            return
        media_type = self.type_filter.currentText()
        self.status_text = tr("search.running")
        self.empty_label.setText(self.status_text)
        self.empty_box.setVisible(True)
        self.table.setVisible(False)
        try:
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
        self.table.setRowCount(0)
        for r in self.results:
            row = self.table.rowCount()
            self.table.insertRow(row)
            thumb = QTableWidgetItem()
            thumb.setIcon(QIcon(placeholder_pixmap(r.title, QSize(56, 32))))
            self.table.setItem(row, 0, thumb)
            self.table.setItem(row, 1, QTableWidgetItem(r.title))
            self.table.setItem(row, 2, QTableWidgetItem(r.media_type or "-"))
            year = r.extra.get("year") if isinstance(r.extra, dict) else None
            self.table.setItem(row, 3, QTableWidgetItem(str(year) if year else "-"))
            rating = r.extra.get("rating") if isinstance(r.extra, dict) else None
            self.table.setItem(row, 4, QTableWidgetItem(f"{rating:.1f}" if isinstance(rating, (int, float)) else "-"))
        has = bool(self.results)
        self.table.setVisible(has)
        self.empty_box.setVisible(not has)
        if not has:
            self.empty_label.setText(tr("search.empty_results"))
        self.count_label.setText(tr("search.count").format(n=len(self.results)))

    def _on_cell_changed(self, row: int, *_args) -> None:
        if 0 <= row < len(self.results):
            self.panel.show_media(self.results[row])
