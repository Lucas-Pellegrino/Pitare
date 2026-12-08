"""Panneau de droite partage (Recherche & Catalogue) : navigation interne
fiche média -> saisons -> episodes -> streams, avec bouton Retour.

Les appels longs (streams ~30 s mesures) tournent dans un QThread pour ne
pas geler l'UI. Etats : empty / loading / error (+ bouton Réessayer) / vues
de la pile de navigation.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..daemon.client import DaemonError, ElementumClient, TorrentResult
from ..i18n import tr
from ..media import format_size

SHOW_TYPES = ("show", "serie", "tv")
LIST_VIEWS = ("media", "seasons", "episodes", "streams")


class _FetchWorker(QThread):
    """Fetch générique dans un thread (streams ~30 s : evite le gel de l'UI)."""

    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], object]) -> None:
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self._fn())
        except DaemonError as exc:
            self.failed.emit(str(exc))


class MediaDetailPanel(QWidget):
    """Panneau detail avec pile de navigation : media / saisons / episodes / streams."""

    play_requested = Signal(object)  # emet un TorrentResult (stream choisi)

    def __init__(self, client: ElementumClient) -> None:
        super().__init__()
        self.client = client
        self._stack: list[tuple[str, object]] = []  # (view_name, payload mis en cache)
        self._view = "empty"
        self._worker: _FetchWorker | None = None
        self._intent: tuple[str, Callable[[], object]] | None = None  # pour Réessayer
        self.streams: list[TorrentResult] = []

        self.setObjectName("detailsPanel")
        self.setMinimumWidth(280)
        self.setMaximumWidth(340)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(8)

        header = QHBoxLayout()
        self.back_btn = QPushButton(tr("panel.back"))
        self.back_btn.setObjectName("secondary")
        self.back_btn.clicked.connect(self.back)
        header.addWidget(self.back_btn)
        self.title_label = QLabel("")
        self.title_label.setObjectName("title")
        self.title_label.setWordWrap(True)
        header.addWidget(self.title_label, 1)
        layout.addLayout(header)

        self.list_area = QListWidget()
        self.list_area.itemClicked.connect(self._on_item_clicked)
        self.list_area.itemDoubleClicked.connect(self._on_item_clicked)
        layout.addWidget(self.list_area)

        self.placeholder = QLabel(tr("panel.empty"))
        self.placeholder.setObjectName("placeholder")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setWordWrap(True)
        layout.addWidget(self.placeholder)

        self.error_label = QLabel("")
        self.error_label.setObjectName("subtitle")
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)
        self.retry_btn = QPushButton(tr("panel.retry"))
        self.retry_btn.setObjectName("secondary")
        self.retry_btn.clicked.connect(self._retry)
        layout.addWidget(self.retry_btn)

        layout.addStretch(1)
        self._render()

    @property
    def view(self) -> str:
        return self._view

    # --- navigation publique -------------------------------------------------

    def show_media(self, result: TorrentResult) -> None:
        """Point d'entree : fiche du média, puis saisons (série) ou streams (film)."""
        self._stop_worker()
        self._stack = [("media", result)]
        self._intent = None
        self._set_view("media")
        tmdb_id = int(result.extra.get("tmdb_id") or 0)
        if result.media_type in SHOW_TYPES:
            self._start_fetch("seasons", lambda: self.client.show(tmdb_id))
        else:
            self._start_fetch("streams", lambda: self.client.streams(tmdb_id, "movie"))

    def open_season(self, season_number: int) -> None:
        """Saison -> liste des épisodes."""
        tmdb_id = self._tmdb_id()
        self._start_fetch("episodes", lambda: self.client.season(tmdb_id, int(season_number)))

    def open_episode(self, season: int, episode: int) -> None:
        """Épisode -> liste des streams."""
        tmdb_id = self._tmdb_id()
        self._start_fetch("streams", lambda: self.client.streams(tmdb_id, "episode", int(season), int(episode)))

    def back(self) -> None:
        """Depile et re-affiche la vue précédente depuis son payload en cache."""
        if len(self._stack) <= 1:
            return
        self._stop_worker()
        self._stack.pop()
        self._intent = None
        self._set_view(self._stack[-1][0])

    # --- fetch en thread -----------------------------------------------------

    def _start_fetch(self, view_name: str, fn: Callable[[], object]) -> None:
        self._stop_worker()
        self._intent = (view_name, fn)
        self._set_view("loading")
        worker = _FetchWorker(fn)
        worker.done.connect(self._on_fetch_done)
        worker.failed.connect(self._on_fetch_failed)
        self._worker = worker
        worker.start()

    def _stop_worker(self) -> None:
        """Termine un éventuel worker en cours (évite les fetch qui se chevauchent)."""
        worker, self._worker = self._worker, None
        if worker is None:
            return
        try:
            worker.done.disconnect(self._on_fetch_done)
            worker.failed.disconnect(self._on_fetch_failed)
        except (TypeError, RuntimeError):
            pass
        if worker.isRunning():
            worker.terminate()
            worker.wait(2000)

    def _on_fetch_done(self, payload: object) -> None:
        if self._intent is None:
            return
        view_name, _ = self._intent
        self._stack.append((view_name, payload))
        self._intent = None
        self._set_view(view_name)

    def _on_fetch_failed(self, message: str) -> None:
        self.error_label.setText(message)
        self._set_view("error")

    def _retry(self) -> None:
        """Réessayer relance le fetch de la vue courante."""
        if self._intent is not None:
            view_name, fn = self._intent
            self._start_fetch(view_name, fn)

    # --- rendu ---------------------------------------------------------------

    def _tmdb_id(self) -> int:
        for name, payload in self._stack:
            if name == "media" and isinstance(payload, TorrentResult):
                return int(payload.extra.get("tmdb_id") or 0)
        return 0

    def _set_view(self, view: str) -> None:
        self._view = view
        self._render()

    def _render(self) -> None:
        self.back_btn.setVisible(len(self._stack) > 1)
        self.placeholder.setVisible(self._view == "empty")
        self.error_label.setVisible(self._view == "error")
        self.retry_btn.setVisible(self._view == "error")
        self.list_area.setVisible(self._view in LIST_VIEWS)
        self.list_area.clear()
        self.streams = []

        if self._view == "loading":
            self.title_label.setText(tr("panel.loading"))
            return
        if self._view == "error":
            self.title_label.setText(tr("panel.error"))
            return
        if not self._stack:
            self.title_label.setText("")
            return

        name, payload = self._stack[-1]
        if name == "media":
            result = payload
            self.title_label.setText(result.title)
            meta = f"{result.media_type or '?'}"
            year = result.extra.get("year") if isinstance(result.extra, dict) else None
            if year:
                meta = f"{year} · {meta}"
            item = QListWidgetItem(meta)
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list_area.addItem(item)
        elif name == "seasons":
            show = payload if isinstance(payload, dict) else {}
            self.title_label.setText(str(show.get("title") or ""))
            for season in show.get("seasons", []):
                label = f"Saison {season.get('season_number')} — {season.get('name') or ''} ({season.get('episode_count', '?')} ép.)"
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, season)
                self.list_area.addItem(item)
        elif name == "episodes":
            season = payload if isinstance(payload, dict) else {}
            self.title_label.setText(str(season.get("name") or f"Saison {season.get('season_number')}"))
            for ep in season.get("episodes", []):
                label = f"E{int(ep.get('episode_number') or 0):02d} — {ep.get('name') or ''}"
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, ep)
                self.list_area.addItem(item)
        elif name == "streams":
            self.streams = list(payload or [])
            self.title_label.setText(tr("panel.streams"))
            for stream in self.streams:
                size = format_size(stream.size) if stream.size else "-"
                item = QListWidgetItem(f"{stream.title} [{stream.quality or '?'}] {size} · {stream.seeders} seeders")
                item.setData(Qt.ItemDataRole.UserRole, stream)
                self.list_area.addItem(item)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        if self._view == "seasons":
            season = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(season, dict):
                self.open_season(int(season.get("season_number") or 0))
        elif self._view == "episodes":
            ep = item.data(Qt.ItemDataRole.UserRole)
            _, payload = self._stack[-1]
            season_number = int(payload.get("season_number") or 0) if isinstance(payload, dict) else 0
            if isinstance(ep, dict):
                self.open_episode(season_number, int(ep.get("episode_number") or 0))
        elif self._view == "streams":
            stream = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(stream, TorrentResult):
                self.play_requested.emit(stream)
