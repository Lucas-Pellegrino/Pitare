"""Fenetre principale : recherche, filtres, resultats, lecture et progression."""

from __future__ import annotations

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
    QTabWidget,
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
        self.resize(1000, 640)

        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)

        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        root.addWidget(tabs)

        search_page = QWidget()
        layout = QVBoxLayout(search_page)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)
        tabs.addTab(search_page, "Recherche")

        header = QHBoxLayout()
        title = QLabel("Pitare")
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch(1)
        self.daemon_label = QLabel("")
        self.daemon_label.setObjectName("subtitle")
        header.addWidget(self.daemon_label)
        layout.addLayout(header)

        search_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Rechercher un titre, une annee, un film ou une serie...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.returnPressed.connect(self._on_search)
        search_btn = QPushButton("Rechercher")
        search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        search_btn.clicked.connect(self._on_search)
        search_row.addWidget(self.search_input, 1)
        search_row.addWidget(search_btn)
        layout.addLayout(search_row)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.type_filter = QComboBox()
        self.type_filter.addItems(["Tous les types", "film", "serie"])
        self.quality_filter = QComboBox()
        self.quality_filter.addItems(["Toutes qualites", "720p", "1080p", "2160p", "4K"])
        self.sort_order = QComboBox()
        self.sort_order.addItems(["Pertinence", "Seeders", "Taille"])
        for combo in (self.type_filter, self.quality_filter, self.sort_order):
            combo.currentIndexChanged.connect(self._apply_filters)
            filter_row.addWidget(combo)
        self.count_label = QLabel("")
        self.count_label.setObjectName("subtitle")
        filter_row.addStretch(1)
        filter_row.addWidget(self.count_label)
        layout.addLayout(filter_row)

        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(self._on_play_selected)
        layout.addWidget(self.table, 1)

        self.empty_label = QLabel("Lancez une recherche pour afficher les resultats.")
        self.empty_label.setObjectName("empty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty_label)
        self.empty_label.setVisible(True)
        self.table.setVisible(False)

        bottom = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress.setFormat("Telechargement %p%")
        self.status_label = QLabel("")
        self.status_label.setObjectName("status")
        stop_btn = QPushButton("Arreter")
        stop_btn.setObjectName("danger")
        stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        stop_btn.clicked.connect(self._on_stop)
        bottom.addWidget(self.progress, 1)
        bottom.addWidget(self.status_label)
        bottom.addWidget(stop_btn)
        layout.addLayout(bottom)

        from .catalogue import CatalogueWidget

        self.catalogue = CatalogueWidget(client)
        self.catalogue.play_requested.connect(self._play)
        tabs.addTab(self.catalogue, "Catalogue")

        self.setCentralWidget(central)
        self.statusBar().showMessage("")
        self._refresh_daemon_label()

        menu = self.menuBar()
        file_menu = menu.addMenu("&Fichier")
        quit_action = file_menu.addAction("&Quitter")
        quit_action.triggered.connect(self.close)
        options_menu = menu.addMenu("&Options")
        providers_action = options_menu.addAction("&Providers...")
        providers_action.triggered.connect(self.open_providers_dialog)
        settings_action = options_menu.addAction("&Parametres...")
        settings_action.triggered.connect(self.open_settings_dialog)

    def _refresh_daemon_label(self) -> None:
        ok = self.client.ping()
        self.daemon_label.setText(
            f"daemon : {self.client.base_url} (en ligne)" if ok else f"daemon : {self.client.base_url} (hors ligne)"
        )

    def _on_search(self) -> None:
        query = self.search_input.text().strip()
        if not query:
            return
        self.statusBar().showMessage(f"Recherche de \u00ab {query} \u00bb...")
        media_type = self.type_filter.currentText()
        try:
            self.results = self.client.search(query, None if media_type == "Tous les types" else media_type)
        except DaemonError as exc:
            QMessageBox.warning(self, "Daemon indisponible", str(exc))
            return
        if not self.results:
            self.statusBar().showMessage("Aucun resultat.")
        else:
            self.statusBar().showMessage(f"{len(self.results)} resultat(s) pour \u00ab {query} \u00bb")
        self._apply_filters()

    def _apply_filters(self) -> None:
        quality = self.quality_filter.currentText()
        items = self._visible_results()
        self.table.setRowCount(0)
        for row, r in enumerate(items):
            self.table.insertRow(row)
            for col, value in enumerate(
                [r.title, r.quality, format_size(r.size), str(r.seeders), r.source]
            ):
                item = QTableWidgetItem(value)
                if col in (2, 3):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, col, item)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(True)
        has_results = bool(items)
        self.table.setVisible(has_results)
        self.empty_label.setVisible(not has_results)
        self.count_label.setText(f"{len(items)} / {len(self.results)} affiche(s)")

    def _selected_result(self) -> TorrentResult | None:
        row = self.table.currentRow()
        shown = self._visible_results()
        return shown[row] if 0 <= row < len(shown) else None

    def _visible_results(self) -> list[TorrentResult]:
        quality = self.quality_filter.currentText()
        items = [
            r for r in self.results
            if quality == "Toutes qualites" or quality.lower() in r.quality.lower()
        ]
        sort = self.sort_order.currentText()
        if sort == "Seeders":
            items.sort(key=lambda r: r.seeders, reverse=True)
        elif sort == "Taille":
            items.sort(key=lambda r: r.size, reverse=True)
        return items

    def _on_play_selected(self) -> None:
        result = self._selected_result()
        if result is not None:
            self._play(result)

    def _play(self, result: TorrentResult) -> None:
        file_index = None
        if result.media_type in ("tv", "serie", "episode") or "pack" in result.title.lower():
            try:
                from .episode_dialog import EpisodeDialog, video_files

                videos = video_files(self.client.files(result.uri))
            except DaemonError:
                videos = []
            if len(videos) > 1:
                dialog = EpisodeDialog(result.title, videos, self)
                if not dialog.exec():
                    return
                file_index = dialog.selected_index
        try:
            stream_url = self.client.stream_url(result.uri, file_index)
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
        self.statusBar().showMessage(f"Lecture en cours : {result.title}")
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
        self.statusBar().showMessage("Lecture arretee.")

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
