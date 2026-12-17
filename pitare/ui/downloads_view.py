"""Vue telechargements : torrents en cours (vitesse, ETA, progression, actions).

C'est aussi le centre de contrôle de la LECTURE : la ligne du torrent avec
`has_player` est marquée « en lecture », avec les actions réouvrir le lecteur /
kill le lecteur / arrêter, un panneau détail (position, buffer, réseau,
sous-titres), et la file d'attente en section haute."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..daemon.client import DaemonError, ElementumClient
from ..i18n import tr, tr_plural
from ..media import format_size
from .queue_panel import QueuePanel

HEADER_KEYS = ["downloads.col.name", "downloads.col.progress", "downloads.col.dl",
               "downloads.col.up", "downloads.col.eta", "downloads.col.state"]

PROGRESS_COL = HEADER_KEYS.index("downloads.col.progress")
HAS_PLAYER_ROLE = Qt.ItemDataRole.UserRole + 1


def format_eta(seconds: float) -> str:
    """ETA lisible : '45s', '2min05s', '1h02'."""
    if seconds <= 0:
        return "-"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h:
        return tr("downloads.eta_h").format(h=h, m=m)
    if m:
        return tr("downloads.eta_ms").format(m=m, s=s)
    return tr("downloads.eta_s").format(s=s)


def format_hms(seconds: float) -> str:
    s = int(seconds or 0)
    return f"{s // 60}:{s % 60:02d}"


class DownloadsView(QWidget):
    # actions de lecture (info_hash du torrent concerné)
    reopen_playback = Signal(str)
    kill_player = Signal(str)
    stop_playback = Signal(str)
    pick_subtitles = Signal(str)
    # file d'attente (réémission des signaux du QueuePanel)
    queue_play_at = Signal(int)
    queue_removed = Signal(int)
    queue_cleared = Signal()

    def __init__(self, client: ElementumClient) -> None:
        super().__init__()
        self.client = client
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        from . import icons as ui_icons
        from .empty_state import ICON_COLOR

        # --- file d'attente (section haute, masquée quand vide) ---
        self.queue_panel = QueuePanel(self)
        self.queue_panel.setVisible(False)
        self.queue_panel.play_at.connect(self.queue_play_at)
        self.queue_panel.removed.connect(self.queue_removed)
        self.queue_panel.cleared.connect(self.queue_cleared)
        layout.addWidget(self.queue_panel)

        self.empty_wrap = QWidget()
        ew = QVBoxLayout(self.empty_wrap)
        ew.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ew.setSpacing(8)
        eic = QLabel()
        eic.setPixmap(ui_icons.pixmap("download", 48, ICON_COLOR))
        eic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ew.addWidget(eic)
        self.empty_label = QLabel(tr("downloads.empty"))
        self.empty_label.setObjectName("empty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ew.addWidget(self.empty_label)
        layout.addWidget(self.empty_wrap, 1)
        self.table = QTableWidget(0, len(HEADER_KEYS))
        self.table.setHorizontalHeaderLabels([tr(k) for k in HEADER_KEYS])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        # N3 : aucune colonne ne tronque son en-tête (« Progression » tient entier).
        # Colonne NOM en Stretch, les autres à leur taille de contenu (ResizeToContents),
        # la dernière (état) non étirée sur toute la largeur.
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, len(HEADER_KEYS)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table, 1)

        # --- panneau détail de la lecture en cours ---
        self.detail_panel = QFrame()
        self.detail_panel.setObjectName("playbackDetail")
        self.detail_panel.setVisible(False)
        dl = QVBoxLayout(self.detail_panel)
        dl.setContentsMargins(12, 8, 12, 8)
        dl.setSpacing(4)
        self.detail_pos_label = QLabel("")
        self.detail_buffer_label = QLabel("")
        self.detail_rate_label = QLabel("")
        self.detail_peers_label = QLabel("")
        for lbl in (self.detail_pos_label, self.detail_buffer_label,
                    self.detail_rate_label, self.detail_peers_label):
            lbl.setObjectName("subtitle")
            dl.addWidget(lbl)
        sub_row = QHBoxLayout()
        self.detail_sub_label = QLabel("")
        self.detail_sub_label.setObjectName("subtitle")
        sub_row.addWidget(self.detail_sub_label, 1)
        self.pick_subtitles_btn = QPushButton(tr("downloads.pick_subtitles"))
        self.pick_subtitles_btn.setObjectName("secondary")
        self.pick_subtitles_btn.clicked.connect(self._on_pick_subtitles)
        sub_row.addWidget(self.pick_subtitles_btn)
        dl.addLayout(sub_row)
        layout.addWidget(self.detail_panel)

        btn_row = QHBoxLayout()
        self.pause_btn = QPushButton(tr("downloads.pause"))
        self.resume_btn = QPushButton(tr("downloads.resume"))
        self.delete_btn = QPushButton(tr("downloads.delete"))
        self.reopen_btn = QPushButton(tr("downloads.reopen_player"))
        self.kill_btn = QPushButton(tr("downloads.kill_player"))
        self.stop_btn = QPushButton(tr("downloads.stop_playback"))
        for b in (self.pause_btn, self.resume_btn, self.delete_btn,
                  self.reopen_btn, self.kill_btn, self.stop_btn):
            b.setObjectName("secondary")
            btn_row.addWidget(b)
        self.delete_btn.setObjectName("danger")  # après la boucle, sinon écrasé
        self.stop_btn.setObjectName("danger")
        self.reopen_btn.clicked.connect(lambda: self._emit_playback(self.reopen_playback))
        self.kill_btn.clicked.connect(lambda: self._emit_playback(self.kill_player))
        self.stop_btn.clicked.connect(lambda: self._emit_playback(self.stop_playback))
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        self.pause_btn.clicked.connect(lambda: self._action("pause"))
        self.resume_btn.clicked.connect(lambda: self._action("resume"))
        self.delete_btn.clicked.connect(lambda: self._action("delete"))

        self.table.itemSelectionChanged.connect(self._update_actions)
        self._update_actions()
        self.status_label = QLabel("")
        self.status_label.setObjectName("subtitle")
        layout.addWidget(self.status_label)
        self._poll_worker = None
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.refresh)

    def set_queue_titles(self, titles: list) -> None:
        """Pousse la file d'attente (titres) vers le panneau intégré."""
        items = [type("Q", (), {"title": t})() for t in titles]  # QueuePanel.set_queue attend des objets .title
        self.queue_panel.set_queue(items)
        self.queue_panel.setVisible(bool(titles))

    def select_torrent(self, info_hash: str) -> None:
        """Sélectionne la ligne d'un torrent (par info_hash) et affiche son panneau détail."""
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None and (item.data(Qt.ItemDataRole.UserRole) or item.text()) == info_hash:
                self.table.setCurrentCell(row, 0)
                return

    def _selected_info_hash(self) -> str | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        return item.data(Qt.ItemDataRole.UserRole) or item.text()

    def _selected_has_player(self) -> bool:
        row = self.table.currentRow()
        if row < 0:
            return False
        item = self.table.item(row, 0)
        return bool(item is not None and item.data(HAS_PLAYER_ROLE))

    def _emit_playback(self, signal) -> None:
        h = self._selected_info_hash()
        if h:
            signal.emit(h)

    def _on_pick_subtitles(self) -> None:
        h = self._selected_info_hash()
        if h:
            self.pick_subtitles.emit(h)

    def refresh(self) -> None:
        """Rafraîchit via un PollWorker : client.status() ne bloque jamais le thread UI."""
        if getattr(self, "_poll_worker", None) is not None and self._poll_worker.isRunning():
            return
        from .workers import PollWorker, bind_worker

        w = PollWorker(lambda: self.client.status(fast=True))
        bind_worker(self, '_poll_worker', w)
        w.done.connect(self._on_status_done)
        w.failed.connect(self._on_status_failed)
        w.start()

    def _on_status_failed(self, _msg: str) -> None:
        self.status_label.setText(tr("downloads.offline"))

    def _on_status_done(self, status: dict) -> None:
        # la sélection courante est mémorisée par info_hash (stable), pas par ligne
        selected_hash = None
        current_row = self.table.currentRow()
        current_item = self.table.item(current_row, 0) if current_row >= 0 else None
        if current_item is not None:
            selected_hash = current_item.data(Qt.ItemDataRole.UserRole) or current_item.text()
        torrents = status.get("torrents", [])
        if isinstance(torrents, dict):
            torrents = list(torrents.values())
        self.table.setRowCount(0)
        for row, t in enumerate(torrents):
            self.table.insertRow(row)
            prog = float(t.get("progress", 0) or 0)
            rate = int(t.get("download_rate", 0) or 0)
            size = int(t.get("size_bytes", 0) or 0)
            remaining = max(0, size * (1 - prog))
            eta = format_eta(remaining / rate) if rate > 0 and remaining > 0 else "-"
            has_player = bool(t.get("has_player"))
            cells = [
                str(t.get("name", t.get("info_hash", ""))),
                None,  # colonne progression : QProgressBar en cellWidget (A7)
                tr("downloads.rate").format(v=f"{rate / 1024:.0f}"),
                tr("downloads.rate").format(v=f"{int(t.get('upload_rate', 0) or 0) / 1024:.0f}"),
                eta,
                self._state_label(str(t.get("state", "")), has_player=has_player),  # traduit (A8)
            ]
            for col, value in enumerate(cells):
                if col == 1:
                    # F10 : cellule progression = barre 8px (sans texte interne) + label "%" a droite
                    cell = QWidget()
                    cell.setObjectName("dlProgressCell")
                    h = QHBoxLayout(cell)
                    h.setContentsMargins(8, 0, 8, 0)
                    h.setSpacing(8)
                    bar = QProgressBar()
                    bar.setObjectName("dlProgress")
                    bar.setRange(0, 100)
                    pct_val = round(prog * 100)  # même arrondi pour la barre ET le label
                    bar.setValue(pct_val)
                    bar.setTextVisible(False)
                    bar.setFixedHeight(8)
                    h.addWidget(bar, 1)
                    pct = QLabel(f"{pct_val}%")
                    pct.setObjectName("dlPercent")
                    pct.setMinimumWidth(34)
                    pct.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    h.addWidget(pct)
                    self.table.setCellWidget(row, col, cell)
                    continue
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, t.get("info_hash", ""))
                    item.setData(HAS_PLAYER_ROLE, has_player)
                if col in (2, 3):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, col, item)
        if selected_hash is not None:
            # restaure la sélection sur la ligne du même torrent (la liste peut être réordonnée)
            for row in range(self.table.rowCount()):
                name_item = self.table.item(row, 0)
                info_hash = name_item.data(Qt.ItemDataRole.UserRole) or name_item.text()
                if info_hash == selected_hash:
                    self.table.setCurrentCell(row, 0)
                    break
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setVisible(bool(torrents))
        self.empty_wrap.setVisible(not torrents)
        self.status_label.setText(tr_plural("downloads.count", len(torrents)))
        self._fit_progress_column()
        self._update_actions()

    def _fit_progress_column(self) -> None:
        """N3 : colonne Progression assez large pour son en-tête ET la cellule (barre 8px + %)."""
        header = self.table.horizontalHeader()
        fm = header.fontMetrics()
        need = fm.horizontalAdvance(tr("downloads.col.progress")) + 24  # marge padding + indicateur de tri
        for row in range(self.table.rowCount()):
            cell = self.table.cellWidget(row, PROGRESS_COL)
            if cell is not None:
                need = max(need, cell.minimumSizeHint().width())
        if header.sectionSize(PROGRESS_COL) < need:
            header.resizeSection(PROGRESS_COL, need)

    @staticmethod
    def _state_label(state: str, has_player: bool = False) -> str:
        """Traduit l'état brut du daemon (downloading, seeding...) via i18n.
        has_player -> état spécial « en lecture »."""
        if has_player:
            return tr("downloads.state.playing")
        key = f"downloads.state.{state}"
        return tr(key) if tr(key) != key else state

    def update_playback_detail(self, session: dict, pos: float, dur: float, sub_state: str) -> None:
        """Remplit le panneau détail de la ligne en lecture sélectionnée."""
        if not self._selected_has_player():
            self.detail_panel.setVisible(False)
            return
        session = session or {}
        buffer_pct = int(round(float(session.get("buffer_progress", 0) or 0)))
        rate = int(session.get("download_rate", 0) or 0)
        peers = int(session.get("peers", 0) or 0)
        seeds = int(session.get("seeds", 0) or 0)
        state = str(session.get("state", ""))
        self.detail_pos_label.setText(
            tr("downloads.detail.pos").format(pos=format_hms(pos), dur=format_hms(dur) if dur > 0 else "-"))
        self.detail_buffer_label.setText(tr("downloads.detail.buffer").format(pct=buffer_pct, state=state))
        self.detail_rate_label.setText(tr("downloads.detail.rate").format(v=format_size(rate)))
        self.detail_peers_label.setText(tr("downloads.detail.peers").format(peers=peers, seeds=seeds))
        self.detail_sub_label.setText(tr("downloads.detail.subtitles").format(state=sub_state or "-"))
        self.detail_panel.setVisible(True)

    def _update_actions(self) -> None:
        """Actions contextuelles : desactivees sans selection ; les actions de
        lecture (réouvrir/kill/arrêter) ne visent que la ligne « en lecture »."""
        has_selection = self.table.currentRow() >= 0
        for b in (self.pause_btn, self.resume_btn, self.delete_btn):
            b.setEnabled(has_selection)
        playing = self._selected_has_player()
        for b in (self.reopen_btn, self.kill_btn, self.stop_btn):
            b.setEnabled(playing)

    def _action(self, action: str) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        name_item = self.table.item(row, 0)
        if not name_item:
            return
        info_hash = name_item.data(Qt.ItemDataRole.UserRole) or name_item.text()
        if action == "delete":
            from PySide6.QtWidgets import QMessageBox

            if (
                QMessageBox.question(
                    self, tr("confirm.title"),
                    tr("confirm.delete_torrent").format(name=name_item.text()),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
        try:
            self.client.control_torrent(action, info_hash)
        except DaemonError:
            pass
        self.refresh()

    def start(self) -> None:
        self.refresh()
        self.timer.start()

    def stop(self) -> None:
        self.timer.stop()
