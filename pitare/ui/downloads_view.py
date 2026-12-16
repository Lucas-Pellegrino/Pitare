"""Vue telechargements : torrents en cours (vitesse, ETA, progression, actions)."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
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

HEADER_KEYS = ["downloads.col.name", "downloads.col.progress", "downloads.col.dl",
               "downloads.col.up", "downloads.col.eta", "downloads.col.state"]

PROGRESS_COL = HEADER_KEYS.index("downloads.col.progress")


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


class DownloadsView(QWidget):
    def __init__(self, client: ElementumClient) -> None:
        super().__init__()
        self.client = client
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        from . import icons as ui_icons
        from .empty_state import ICON_COLOR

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
        btn_row = QHBoxLayout()
        self.pause_btn = QPushButton(tr("downloads.pause"))
        self.resume_btn = QPushButton(tr("downloads.resume"))
        self.delete_btn = QPushButton(tr("downloads.delete"))
        for b in (self.pause_btn, self.resume_btn, self.delete_btn):
            b.setObjectName("secondary")
            btn_row.addWidget(b)
        self.delete_btn.setObjectName("danger")  # après la boucle, sinon écrasé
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
            cells = [
                str(t.get("name", t.get("info_hash", ""))),
                None,  # colonne progression : QProgressBar en cellWidget (A7)
                tr("downloads.rate").format(v=f"{rate / 1024:.0f}"),
                tr("downloads.rate").format(v=f"{int(t.get('upload_rate', 0) or 0) / 1024:.0f}"),
                eta,
                self._state_label(str(t.get("state", ""))),  # traduit (A8)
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
    def _state_label(state: str) -> str:
        """Traduit l'état brut du daemon (downloading, seeding...) via i18n."""
        key = f"downloads.state.{state}"
        return tr(key) if tr(key) != key else state

    def _update_actions(self) -> None:
        """Actions contextuelles : desactivees sans selection."""
        has_selection = self.table.currentRow() >= 0
        for b in (self.pause_btn, self.resume_btn, self.delete_btn):
            b.setEnabled(has_selection)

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
