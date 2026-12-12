"""Dialogue de choix du fichier video interne d'un torrent (packs / series)."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from ..i18n import tr, tr_plural
from ..media import format_size, video_files

__all__ = ["EpisodeDialog", "format_size", "video_files"]


class EpisodeDialog(QDialog):
    def __init__(self, title: str, files: list[dict], parent=None) -> None:
        super().__init__(parent)
        from .theme import apply_dialog_shadow

        apply_dialog_shadow(self)
        self.setWindowTitle(tr("episode.dialog.title").format(title=title))
        # F11 : taille au contenu, sans jamais depasser ~70% de la hauteur de l'ecran
        self.setMinimumWidth(640)
        screen = self.screen() or QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else None
        screen_h = avail.height() if avail is not None else 1080
        self._max_height = max(320, int(screen_h * 0.7))
        self.setMaximumHeight(self._max_height)
        self.selected_index: int | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)
        title = QLabel(tr("episode.dialog.title").format(title=title))
        title.setObjectName("title")
        layout.addWidget(title)
        layout.addWidget(QLabel(tr_plural("episode.files_count", len(files))))
        from .rows import RowWidget

        self.list = QListWidget()
        for i, f in enumerate(files):
            name = f.get("name") or tr("episode.file_n").format(n=i)
            size = format_size(int(f.get("size") or 0))
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 56))
            item.setData(Qt.ItemDataRole.UserRole, i)
            self.list.addItem(item)
            self.list.setItemWidget(item, RowWidget(title=name, subtitle=tr("episode.file_kind"), meta=size, icon_size=40))
        if self.list.count():
            self.list.setCurrentRow(0)
        self.list.doubleClicked.connect(self.accept)
        self.list.itemActivated.connect(self.accept)  # Entrée = valider
        # F11 : la liste s'etire (stretch 1) mais sa hauteur est bornee :
        # au contenu (min 120 px), plafonnee a 360 px -> scroll au-dela
        rows = self.list.count()
        cap = min(360, max(120, self._max_height - 200))
        self.list.setMinimumHeight(min(cap, max(120, rows * 58 + 4)))
        self.list.setMaximumHeight(cap)
        layout.addWidget(self.list, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        # F11 : le dialog se taille au contenu (plus de grand vide sous la liste)
        self.adjustSize()

    def _on_accept(self) -> None:
        item = self.list.currentItem()
        self.selected_index = item.data(Qt.ItemDataRole.UserRole) if item else None
        self.accept()



