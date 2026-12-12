"""Panneau file d'attente : liste des torrents en attente de lecture.

Ancré en bas à droite au-dessus du mini-lecteur (positionné par MainWindow).
Signaux : play_at(index) = lire cet élément, removed(index) = retirer,
cleared() = vider. MainWindow synchronise self.queue depuis ces signaux.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from ..i18n import tr
from .theme import shadow


class QueuePanel(QFrame):
    play_at = Signal(int)  # index dans la file -> lecture immédiate
    removed = Signal(int)  # index retiré de la file
    cleared = Signal()  # file vidée
    changed = Signal()  # le contenu a changé (boutons à rafraîchir)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("queuePanel")
        shadow(self, level=2)
        self.setMinimumWidth(340)
        self.setMaximumHeight(320)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        title = QLabel(tr("mini.queue"))
        title.setObjectName("sectionLabel")
        layout.addWidget(title)

        self.list = QListWidget()
        self.list.setObjectName("queueList")
        self.list.currentRowChanged.connect(lambda _: self._refresh_buttons())
        layout.addWidget(self.list)

        btns = QHBoxLayout()
        self.play_btn = QPushButton(tr("queue.play"))
        self.play_btn.clicked.connect(self._on_play)
        self.remove_btn = QPushButton(tr("queue.remove"))
        self.remove_btn.setObjectName("secondary")
        self.remove_btn.clicked.connect(self._on_remove)
        self.clear_btn = QPushButton(tr("queue.clear"))
        self.clear_btn.setObjectName("danger")
        self.clear_btn.clicked.connect(self.clear)
        btns.addWidget(self.play_btn)
        btns.addWidget(self.remove_btn)
        btns.addStretch(1)
        btns.addWidget(self.clear_btn)
        layout.addLayout(btns)

        self.setVisible(False)
        self._refresh_buttons()

    def set_queue(self, items: list) -> None:
        """Rebuild la liste depuis la file (appelé par MainWindow à chaque changement)."""
        self.list.clear()
        for it in items:
            QListWidgetItem(it.title, self.list)
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        has = self.list.count() > 0
        self.play_btn.setEnabled(has)
        self.remove_btn.setEnabled(has and self.list.currentRow() >= 0)
        self.clear_btn.setEnabled(has)

    def _on_play(self) -> None:
        row = self.list.currentRow()
        if row >= 0:
            self.play_at.emit(row)

    def _on_remove(self) -> None:
        self.remove_at(self.list.currentRow())

    def remove_at(self, row: int) -> None:
        """Retire l'élément `row` du panneau et notifie MainWindow (self.queue)."""
        if 0 <= row < self.list.count():
            self.list.takeItem(row)
            self._refresh_buttons()
            self.removed.emit(row)
            self.changed.emit()

    def clear(self) -> None:
        n = self.list.count()
        if not n:
            return
        from PySide6.QtWidgets import QMessageBox

        from ..i18n import tr, tr_plural

        if (
            QMessageBox.question(
                self, tr("confirm.title"), tr_plural("confirm.clear_queue", n),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.list.clear()
        self._refresh_buttons()
        self.cleared.emit()
        self.changed.emit()
