"""Fenetre principale : sidebar, vues empilees, panneau details, mini-lecteur."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHeaderView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import Settings, default_config_dir
from ..daemon.client import DaemonError, ElementumClient, TorrentResult
from ..i18n import set_language, tr
from ..library import Library
from ..media import video_files
from ..player import Player, PlayerError
from ..subtitles import download_subtitle
from .catalogue import CatalogueWidget
from .details_panel import DetailsPanel
from .downloads_view import DownloadsView
from .history_view import HistoryView
from .mini_player import MiniPlayer
from .sidebar import NavSidebar

HEADERS = ["", "Titre", "Qualite", "Taille (Mo)", "Seeders"]
EPISODE_RE = re.compile(r"^(?P<base>.*?)\s*[Ss](?P<season>\d{1,2})[Ee](?P<episode>\d{1,3})\s*$")


def format_size(size_bytes: int) -> str:
    return f"{size_bytes / (1024 ** 2):.0f}" if size_bytes else "-"


class _StreamsWorker(QThread):
    """Recherche les streams dans un thread : Burst agrege des dizaines de
    providers et la reponse depasse souvent 30 s (le gel de l'UI et le timeout
    30 s provoquaient 'daemon injoignable ... Read timed out')."""

    done = Signal(object)  # list[TorrentResult]
    failed = Signal(str)

    def __init__(self, client: ElementumClient, tmdb_id: int, kind: str,
                 season: int | None, episode: int | None) -> None:
        super().__init__()
        self._client = client
        self._tmdb_id = tmdb_id
        self._kind = kind
        self._season = season
        self._episode = episode

    def run(self) -> None:
        try:
            self.done.emit(self._client.streams(self._tmdb_id, self._kind, self._season, self._episode))
        except DaemonError as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, client: ElementumClient, player: Player) -> None:
        super().__init__()
        self.settings = settings
        self.client = client
        self.player = player
        self.library = Library(default_config_dir() / "library.json")
        self.results: list[TorrentResult] = []
        self.queue: list[TorrentResult] = []
        self.current: TorrentResult | None = None
        self.session_id: str | None = None
        self._media_back: list[TorrentResult] | None = None
        self._streams_of: str = ""
        self._streams_worker: _StreamsWorker | None = None
        self._streams_pending: TorrentResult | None = None
        set_language(settings.language)

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(2000)
        self._status_timer.timeout.connect(self._poll_status)

        self._daemon_timer = QTimer(self)
        self._daemon_timer.setInterval(5000)
        self._daemon_timer.timeout.connect(self._refresh_daemon_label)
        self._daemon_timer.start()

        self.setWindowTitle(tr("app.title"))
        self.resize(1280, 720)

        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(16, 12, 16, 12)
        top.setSpacing(12)
        self.page_title = QLabel(tr("nav.search"))
        self.page_title.setObjectName("pageTitle")
        top.addWidget(self.page_title)
        top.addStretch(1)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("search.placeholder"))
        self.search_input.setClearButtonEnabled(True)
        self.search_input.returnPressed.connect(self._on_search)
        self.search_input.setMaximumWidth(480)
        top.addWidget(self.search_input, 1)
        search_btn = QPushButton(tr("search.button"))
        search_btn.clicked.connect(self._on_search)
        top.addWidget(search_btn)
        self.daemon_label = QLabel("")
        self.daemon_label.setObjectName("daemonPill")
        top.addWidget(self.daemon_label)
        root.addLayout(top)

        body = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(body, 1)

        self.sidebar = NavSidebar(tr)
        self.sidebar.settings_requested.connect(self.open_settings_dialog)
        body.addWidget(self.sidebar)

        self.stack = QStackedWidget()
        body.addWidget(self.stack)

        search_page = QWidget()
        slayout = QVBoxLayout(search_page)
        slayout.setContentsMargins(12, 8, 12, 8)
        slayout.setSpacing(8)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.type_filter = QComboBox()
        self.type_filter.addItems(["Tous les types", "film", "serie", "tv"])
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
        slayout.addLayout(filter_row)

        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(56)
        header0 = self.table.horizontalHeader()
        header0.setStretchLastSection(False)
        header0.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 64)
        header0.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(1, 360)
        for c in (2, 3, 4):
            header0.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(c, 90)
        self.table.doubleClicked.connect(self._on_play_selected)
        self.table.currentCellChanged.connect(self._on_cell_changed)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_context_menu)
        slayout.addWidget(self.table, 1)

        empty_box = QWidget()
        empty_box.setObjectName("emptyBox")
        empty_layout = QVBoxLayout(empty_box)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.setSpacing(8)
        empty_icon = QLabel("\U0001F50D")
        empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_icon.setStyleSheet("font-size: 44px;")
        empty_layout.addWidget(empty_icon)
        self.empty_label = QLabel(tr("empty"))
        self.empty_label.setObjectName("emptyTitle")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_label)
        empty_hint = QLabel("Films, series, S01E02, ISO Linux...")
        empty_hint.setObjectName("emptyHint")
        empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(empty_hint)
        slayout.addWidget(empty_box, 1)
        self.empty_box = empty_box
        self.empty_label.setVisible(True)
        self.table.setVisible(False)

        self.stack.addWidget(search_page)

        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        self.catalogue = CatalogueWidget(client)
        self.catalogue.play_requested.connect(self._play)
        tabs.addTab(self.catalogue, tr("nav.catalog"))
        self.stack.addWidget(tabs)

        self.downloads = DownloadsView(client)
        self.stack.addWidget(self.downloads)

        self.history_view = HistoryView(self.library)
        self.history_view.play_requested.connect(self._play_entry)
        self.stack.addWidget(self.history_view)

        self.sidebar.section_changed.connect(self._on_section)

        self.details = DetailsPanel()
        self.details.play_clicked.connect(self._play)
        self.details.queue_clicked.connect(self._enqueue)
        self.details.favorite_toggled.connect(self._toggle_favorite)
        body.addWidget(self.details)
        body.setStretchFactor(1, 1)

        self.mini = MiniPlayer()
        self.mini.play_pause_clicked.connect(self._toggle_pause)
        self.mini.stop_clicked.connect(self._on_stop)
        self.mini.next_clicked.connect(self._play_next)
        self.mini.seeked.connect(self._on_seek)
        self.mini.volume_changed.connect(self._on_volume)
        root.addWidget(self.mini)

        self.setCentralWidget(central)
        self.statusBar().showMessage("")
        self._refresh_daemon_label()

        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.search_input.setFocus)
        QShortcut(QKeySequence("Ctrl+L"), self, activated=lambda: self.sidebar.setCurrentRow(0))
        QShortcut(QKeySequence("Ctrl+D"), self, activated=lambda: self.sidebar.setCurrentRow(2))
        QShortcut(QKeySequence("Ctrl+H"), self, activated=lambda: self.sidebar.setCurrentRow(3))
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self._on_stop)

    def _on_section(self, row: int) -> None:
        self.stack.setCurrentIndex(row)
        titles = [tr("nav.search"), tr("nav.catalog"), tr("nav.downloads"), tr("nav.history")]
        if 0 <= row < len(titles):
            self.page_title.setText(titles[row])
        if row == 2:
            self.downloads.start()
        else:
            self.downloads.stop()
        if row == 3:
            self.history_view.refresh()

    def _refresh_daemon_label(self) -> None:
        ok = self.client.ping()
        state = tr("daemon.online") if ok else tr("daemon.offline")
        self.daemon_label.setText(f"\u25CF {state}")
        self.daemon_label.setToolTip(self.client.base_url)
        self.daemon_label.setStyleSheet(
            "QLabel#daemonPill { background: %s; }" % ("#30a46c" if ok else "#e5484d")
        )
        self.sidebar.set_daemon(f"\u25CF {state}", ok)

    def _on_search(self) -> None:
        query = self.search_input.text().strip()
        if not query:
            return
        episode = EPISODE_RE.match(query)
        base_query = episode.group("base") if episode else query
        self.statusBar().showMessage(f"Recherche de \u00ab {base_query} \u00bb...")
        self.empty_label.setText("Recherche en cours...")
        self.empty_box.setVisible(True)
        self.table.setVisible(False)
        media_type = self.type_filter.currentText()
        if episode:
            media_type = "serie"
        try:
            self._media_back = None
            self._streams_of = ""
            self.results = self.client.search(
                base_query, None if media_type == "Tous les types" else media_type
            )
        except DaemonError as exc:
            QMessageBox.warning(self, "Daemon indisponible", str(exc))
            return
        if episode and self.results:
            show = next((r for r in self.results if r.media_type == "show"), self.results[0])
            self._show_streams(show, int(episode.group("season")), int(episode.group("episode")))
            return
        if not self.results:
            self.statusBar().showMessage("Aucun resultat.")
        else:
            self.statusBar().showMessage(f"{len(self.results)} resultat(s)")
        self._apply_filters()

    def _show_streams(self, media: TorrentResult, season: int | None = None, episode: int | None = None) -> None:
        """Affiche les streams (torrents) d'un media TMDB dans la table de resultats.

        La recherche Burst peut durer plusieurs dizaines de secondes : elle
        tourne dans un QThread pour ne pas figer l'UI.
        """
        tmdb_id = media.extra.get("tmdb_id")
        kind = media.media_type or "movie"
        self.statusBar().showMessage(f"Recherche des streams pour \u00ab {media.title} \u00bb...")
        self.empty_label.setText("Recherche des streams...")
        self.empty_box.setVisible(True)
        self.table.setVisible(False)
        if self._streams_worker is not None and self._streams_worker.isRunning():
            self._streams_worker.terminate()
            self._streams_worker.wait(2000)
        self._streams_pending = media
        worker = _StreamsWorker(self.client, tmdb_id, kind, season, episode)
        worker.done.connect(self._on_streams_done)
        worker.failed.connect(self._on_streams_failed)
        worker.finished.connect(lambda w=worker: self._clear_streams_worker(w))
        self._streams_worker = worker
        worker.start()

    def _clear_streams_worker(self, worker: _StreamsWorker) -> None:
        if self._streams_worker is worker:
            self._streams_worker = None

    def _on_streams_done(self, streams: list) -> None:
        media = self._streams_pending
        self._streams_pending = None
        if media is None:
            return
        if self._media_back is None:
            self._media_back = list(self.results)
        self._streams_of = media.title
        self.results = streams
        self.empty_box.setVisible(False)
        self.table.setVisible(True)
        self.statusBar().showMessage(f"{len(streams)} stream(s) pour \u00ab {media.title} \u00bb (double-clic pour lire)")
        self._apply_filters()

    def _on_streams_failed(self, message: str) -> None:
        self._streams_pending = None
        QMessageBox.warning(self, "Daemon indisponible", message)

    def _apply_filters(self) -> None:
        items = self._visible_results()
        self.table.setRowCount(0)
        for row, r in enumerate(items):
            self.table.insertRow(row)
            from .thumbnails import placeholder_pixmap

            thumb = QTableWidgetItem()
            thumb.setIcon(placeholder_pixmap(r.title, QSize(56, 32)).toIcon() if False else __import__("PySide6.QtGui", fromlist=["QIcon"]).QIcon(placeholder_pixmap(r.title, QSize(56, 32))))
            self.table.setItem(row, 0, thumb)
            title_item = QTableWidgetItem(f"{r.title}\n{r.source} - {r.seeders} seeders")
            title_item.setToolTip(r.title)
            self.table.setItem(row, 1, title_item)
            for col, value in enumerate(
                [r.quality, format_size(r.size), str(r.seeders)], start=2
            ):
                item = QTableWidgetItem(value)
                if col in (3, 4):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, col, item)

        self.table.setWordWrap(True)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 64)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(1, 360)
        for c in (2, 3, 4):
            header.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(c, 90)

        self.table.horizontalHeader().setStretchLastSection(True)
        has = bool(items)
        self.table.setVisible(has)
        self.empty_box.setVisible(not has)
        self.count_label.setText(f"{len(items)} / {len(self.results)}")

    def _visible_results(self) -> list[TorrentResult]:
        quality = self.quality_filter.currentText()
        items = [r for r in self.results if quality == "Toutes qualites" or quality.lower() in r.quality.lower()]
        sort = self.sort_order.currentText()
        if sort == "Seeders":
            items.sort(key=lambda r: r.seeders, reverse=True)
        elif sort == "Taille":
            items.sort(key=lambda r: r.size, reverse=True)
        return items

    def _selected_result(self) -> TorrentResult | None:
        row = self.table.currentRow()
        shown = self._visible_results()
        return shown[row] if 0 <= row < len(shown) else None

    def _on_cell_changed(self, row: int, *_args) -> None:
        shown = self._visible_results()
        result = shown[row] if 0 <= row < len(shown) else None
        if result is not None:
            progress = self.library.get_progress(result.uri)
            self.details.set_result(result, self.library.is_favorite(result.uri), progress)

    def _on_context_menu(self, pos) -> None:
        result = self._selected_result()
        if result is None:
            return
        menu = QMenu(self)
        play = menu.addAction(tr("play"))
        queue = menu.addAction(tr("queue.add"))
        fav = menu.addAction(tr("favorite.remove") if self.library.is_favorite(result.uri) else tr("favorite.add"))
        magnet = menu.addAction(tr("copy.magnet"))
        action = menu.exec(self.table.viewport().mapToGlobal(pos))
        if action == play:
            self._play(result)
        elif action == queue:
            self._enqueue(result)
        elif action == fav:
            self._toggle_favorite(result)
        elif action == magnet:
            QApplication.clipboard().setText(result.uri)

    def _on_play_selected(self) -> None:
        result = self._selected_result()
        if result is None:
            return
        if not result.uri:
            self._show_streams(result)
        else:
            self._play(result)

    def _play_entry(self, entry: dict) -> None:
        self._play(TorrentResult(title=entry.get("title", ""), uri=entry.get("uri", "")),
                   start_percent=entry.get("progress", 0) * 100)

    def _enqueue(self, result: TorrentResult) -> None:
        self.queue.append(result)
        self.statusBar().showMessage(f"+ file d'attente ({len(self.queue)}) : {result.title}")

    def _play_next(self) -> None:
        if self.queue:
            self._play(self.queue.pop(0))

    def _toggle_favorite(self, result: TorrentResult) -> None:
        if self.library.is_favorite(result.uri):
            self.library.remove_favorite(result.uri)
        else:
            self.library.add_favorite(result.uri, result.title)
        self.details.set_result(result, self.library.is_favorite(result.uri), self.library.get_progress(result.uri))

    def _play(self, result: TorrentResult, start_percent: float | None = None) -> None:
        if not result.uri:
            self._show_streams(result)
            return
        tmdb_id = result.extra.get("tmdb_id") or 0
        kind = result.media_type if result.media_type in ("movie", "episode") else "movie"
        season = result.extra.get("season")
        episode = result.extra.get("episode")
        try:
            session = self.client.play(result.uri, tmdb_id, kind, season, episode,
                                       info_hash=str(result.extra.get("info_hash") or ""))
            if session.get("state") == "choosing_file":
                files = session.get("files") or []
                videos = video_files(
                    [{"name": f.get("name", ""), "size": f.get("size_bytes", 0), "index": f.get("index")} for f in files]
                )
                file_index = None
                if len(videos) > 1:
                    from .episode_dialog import EpisodeDialog

                    dialog = EpisodeDialog(result.title, videos, self)
                    if not dialog.exec():
                        return
                    file_index = dialog.selected_index
                session = self.client.play(result.uri, tmdb_id, kind, season, episode, file_index=file_index,
                                           info_hash=str(result.extra.get("info_hash") or ""))
            stream_url = session.get("stream_url")
            if not stream_url:
                raise DaemonError("le daemon n'a pas renvoye d'URL de stream")
        except DaemonError as exc:
            QMessageBox.warning(self, "Flux indisponible", str(exc))
            return
        self.session_id = session.get("id")

        sub_path = None
        try:
            sub_path = download_subtitle(
                result.title,
                [self.settings.subtitle_language, self.settings.subtitle_fallback_language],
                Path(default_config_dir() / "subtitles"),
                self.settings.opensubtitles_username,
                self.settings.opensubtitles_password,
            )
        except Exception:
            sub_path = None

        if start_percent is None:
            start_percent = self.library.get_progress(result.uri) * 100 or None
        try:
            self.player.play(stream_url, sub_path, start_percent)
        except PlayerError as exc:
            QMessageBox.warning(self, "Lecteur", str(exc))
            return
        self.current = result
        self.mini.show_track(result.title)
        self.mini.set_playing(True)
        self.statusBar().showMessage(f"Lecture : {result.title}")
        self._status_timer.start()

    def _poll_status(self) -> None:
        if not self.session_id:
            return
        try:
            session = self.client.playback_status(self.session_id)
        except DaemonError:
            return
        percent = float(session.get("buffer_progress", 0) or 0)
        self.mini.set_progress(percent / 100)
        if self.current is not None:
            self.library.record_play(self.current.uri, self.current.title, percent / 100)

    def _toggle_pause(self) -> None:
        try:
            paused = self.player.get_property("pause")
            self.player.pause(not paused)
            self.mini.set_playing(bool(paused))
        except PlayerError:
            pass

    def _on_seek(self, percent: float) -> None:
        try:
            self.player.seek(percent)
        except PlayerError:
            pass

    def _on_volume(self, volume: int) -> None:
        try:
            self.player.set_volume(volume)
        except PlayerError:
            pass

    def _on_stop(self) -> None:
        self._status_timer.stop()
        if self.session_id:
            try:
                self.client.stop_playback(self.session_id)
            except DaemonError:
                pass
            self.session_id = None
        self.player.stop()
        self.mini.setVisible(False)
        self.statusBar().showMessage("Lecture arretee.")
        if self.current is not None:
            self.library.mark_watched(self.current.uri)
            self.current = None

    def open_providers_dialog(self) -> None:
        from .providers_dialog import ProvidersDialog

        dialog = ProvidersDialog(self.settings, self)
        dialog.exec()

    def open_settings_dialog(self) -> None:
        from .settings_dialog import SettingsDialog

        dialog = SettingsDialog(self.settings, self)
        if dialog.exec():
            self.settings = dialog.settings
            from ..i18n import set_language
            from .theme import stylesheet

            set_language(self.settings.language)
            QApplication.instance().setStyleSheet(
                stylesheet(self.settings.theme, self.settings.accent_color, self.settings.density, self.settings.tv_mode)
            )
            self.sidebar.retranslate(tr)
