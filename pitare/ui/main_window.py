"""Fenetre principale : recherche, filtres, resultats, lecture et progression."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import Settings
from ..daemon.client import DaemonError, ElementumClient, TorrentResult
from ..player import Player, PlayerError
from ..subtitles import download_subtitle

HEADERS = ["Titre", "Qualite", "Taille (Mo)", "Seeders", "Source"]


def format_size(size_bytes: int) -> str:
    return f"{size_bytes / (1024 ** 2):.0f}" if size_bytes else "-"


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, client: ElementumClient, player: Player) -> None:
        super().__init__()
        self.settings = settings
        self.client = client
        self.player = player
        self.results: list[TorrentResult] = []
        self._status_timer = QTimer(self)
        self._status_timer.setInterval(2000)
        self._status_timer.timeout.connect(self._poll_status)

        self.setWindowTitle("Pitare")
        self.resize(900, 560)

        central = QWidget(self)
        layout = QVBoxLayout(central)

        search_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Titre, annee, film ou serie...")
        self.search_input.returnPressed.connect(self._on_search)
        search_btn = QPushButton("Rechercher")
        search_btn.clicked.connect(self._on_search)
        search_row.addWidget(self.search_input, 1)
        search_row.addWidget(search_btn)
        layout.addLayout(search_row)

        filter_row = QHBoxLayout()
        self.type_filter = QComboBox()
        self.type_filter.addItems(["Tous", "film", "serie"])
        self.quality_filter = QComboBox()
        self.quality_filter.addItems(["Toutes", "720p", "1080p", "2160p", "4K"])
        self.sort_order = QComboBox()
        self.sort_order.addItems(["Pertinence", "Seeders", "Taille"])
        for w in (self.type_filter, self.quality_filter, self.sort_order):
            w.currentIndexChanged.connect(self._apply_filters)
        filter_row.addWidget(QLabel("Type:"))
        filter_row.addWidget(self.type_filter)
        filter_row.addWidget(QLabel("Qualite:"))
        filter_row.addWidget(self.quality_filter)
        filter_row.addWidget(QLabel("Tri:"))
        filter_row.addWidget(self.sort_order)
        filter_row.addStretch(1)
        layout.addLayout(filter_row)

        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.doubleClicked.connect(self._on_play_selected)
        layout.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.status_label = QLabel("")
        stop_btn = QPushButton("Arreter")
        stop_btn.clicked.connect(self._on_stop)
        bottom.addWidget(self.progress, 1)
        bottom.addWidget(self.status_label)
        bottom.addWidget(stop_btn)
        layout.addLayout(bottom)

        self.setCentralWidget(central)

    def _on_search(self) -> None:
        query = self.search_input.text().strip()
        if not query:
            return
        media_type = self.type_filter.currentText()
        try:
            self.results = self.client.search(query, None if media_type == "Tous" else media_type)
        except DaemonError as exc:
            QMessageBox.warning(self, "Daemon indisponible", str(exc))
            return
        if not self.results:
            self.status_label.setText("Aucun resultat.")
        self._apply_filters()

    def _apply_filters(self) -> None:
        quality = self.quality_filter.currentText()
        items = list(self.results)
        if quality != "Toutes":
            items = [r for r in items if quality.lower() in r.quality.lower()]
        sort = self.sort_order.currentText()
        if sort == "Seeders":
            items.sort(key=lambda r: r.seeders, reverse=True)
        elif sort == "Taille":
            items.sort(key=lambda r: r.size, reverse=True)
        self.table.setRowCount(0)
        for row, r in enumerate(items):
            self.table.insertRow(row)
            for col, value in enumerate(
                [r.title, r.quality, format_size(r.size), str(r.seeders), r.source]
            ):
                item = QTableWidgetItem(value)
                if col in (2, 3):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight)
                self.table.setItem(row, col, item)
        self.table.resizeColumnsToContents()

    def _selected_result(self) -> TorrentResult | None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self.results):
            return None
        shown = self._visible_results()
        return shown[row] if row < len(shown) else None

    def _visible_results(self) -> list[TorrentResult]:
        quality = self.quality_filter.currentText()
        items = [r for r in self.results if quality == "Toutes" or quality.lower() in r.quality.lower()]
        sort = self.sort_order.currentText()
        if sort == "Seeders":
            items.sort(key=lambda r: r.seeders, reverse=True)
        elif sort == "Taille":
            items.sort(key=lambda r: r.size, reverse=True)
        return items

    def _on_play_selected(self) -> None:
        result = self._selected_result()
        if result is None:
            return
        try:
            stream_url = self.client.stream_url(result.uri)
        except DaemonError as exc:
            QMessageBox.warning(self, "Flux indisponible", str(exc))
            return

        sub_path = None
        try:
            sub_path = download_subtitle(
                result.title,
                [self.settings.subtitle_language, self.settings.subtitle_fallback_language],
                Path(self._subtitle_cache_dir()),
                self.settings.opensubtitles_username,
                self.settings.opensubtitles_password,
            )
        except Exception:
            sub_path = None

        try:
            self.player.play(stream_url, sub_path)
        except PlayerError as exc:
            QMessageBox.warning(self, "Lecteur", str(exc))
            return
        self.progress.setVisible(True)
        self.status_label.setText(f"Lecture : {result.title}")
        self._status_timer.start()

    def _poll_status(self) -> None:
        try:
            status = self.client.status()
        except DaemonError:
            return
        done = status.get("progress", status.get("downloaded", 0))
        total = status.get("total", 100)
        if total:
            self.progress.setValue(int(100 * done / total))

    def _on_stop(self) -> None:
        self._status_timer.stop()
        self.player.stop()
        self.progress.setVisible(False)
        self.status_label.setText("Lecture arretee.")

    def _subtitle_cache_dir(self) -> str:
        from ..config import default_config_dir

        return str(default_config_dir() / "subtitles")

    def open_providers_dialog(self) -> None:
        from .providers_dialog import ProvidersDialog

        dialog = ProvidersDialog(self.settings, self)
        dialog.exec()

    def open_settings_dialog(self) -> None:
        from .settings_dialog import SettingsDialog

        dialog = SettingsDialog(self.settings, self)
        if dialog.exec():
            self.settings = dialog.settings
