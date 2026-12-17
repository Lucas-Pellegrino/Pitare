"""Mini-barre de lecture : barre flottante (ombre vers le haut) réduite à
3 actions — réouvrir le lecteur, kill le lecteur, infos (vue téléchargements).

Les contrôles fins (pause, seek, volume, vitesse, plein écran) sont gérés
nativement par mpv (OSD/clavier) : plus de mini-lecteur complet."""

from __future__ import annotations

from PySide6.QtCore import QSize, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from ..i18n import tr
from . import icons as ui_icons
from .theme import shadow
from .thumbnails import placeholder_for, rounded_pixmap
from .tokens import tokens


class MiniPlayer(QWidget):
    reopen_clicked = Signal()
    kill_clicked = Signal()
    info_clicked = Signal()

    def __init__(self, theme: str = "dark") -> None:
        super().__init__()
        self._theme = theme
        t = tokens(theme)
        self.setObjectName("miniPlayer")
        shadow(self, level=3, dy=-4)  # ombre portée vers le haut
        self.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(12)

        # zone media : vignette 56x32 (coins arrondis 6) + titre
        self.thumb = QLabel()
        self.thumb.setObjectName("miniThumb")
        self.thumb.setFixedSize(56, 32)
        self._placeholder_thumb("")
        layout.addWidget(self.thumb)

        self.title_label = QLabel("")
        self.title_label.setObjectName("subtitle")
        layout.addWidget(self.title_label, 1)

        self.reopen_btn = QPushButton()
        self.reopen_btn.setObjectName("secondary")
        self.reopen_btn.setIcon(ui_icons.icon("play", 16, t["text"]))
        self.reopen_btn.setToolTip(tr("mini.reopen"))
        self.reopen_btn.setAccessibleName(tr("mini.reopen"))
        self.reopen_btn.setEnabled(False)  # activé quand une session daemon est vivante
        self.reopen_btn.clicked.connect(self.reopen_clicked)
        layout.addWidget(self.reopen_btn)

        self.kill_btn = QPushButton()
        self.kill_btn.setObjectName("danger")
        self.kill_btn.setIcon(ui_icons.icon("stop", 12, "#FFFFFF"))
        self.kill_btn.setToolTip(tr("mini.kill"))
        self.kill_btn.setAccessibleName(tr("mini.kill"))
        self.kill_btn.clicked.connect(self.kill_clicked)
        layout.addWidget(self.kill_btn)

        self.info_btn = QPushButton()
        self.info_btn.setObjectName("secondary")
        self.info_btn.setIcon(ui_icons.icon("info", 16, t["text"]))
        self.info_btn.setToolTip(tr("mini.info"))
        self.info_btn.setAccessibleName(tr("mini.info"))
        self.info_btn.clicked.connect(self.info_clicked)
        layout.addWidget(self.info_btn)

    def set_theme(self, theme: str) -> None:
        """Recolore les icônes au changement de thème."""
        self._theme = theme
        t = tokens(theme)
        self.reopen_btn.setIcon(ui_icons.icon("play", 16, t["text"]))
        self.info_btn.setIcon(ui_icons.icon("info", 16, t["text"]))

    def set_reopen_enabled(self, enabled: bool) -> None:
        """Réouvrir le lecteur n'a de sens que si la session daemon est vivante
        (stream_url signé encore valide) et le process mpv mort."""
        self.reopen_btn.setEnabled(enabled)

    def _placeholder_thumb(self, title: str) -> None:
        """Vignette par defaut : placeholder degrade + initiales, 56x32 rounded 6."""
        pix = placeholder_for(title or " ", QSize(112, 64), theme=self._theme)
        self.thumb.setPixmap(rounded_pixmap(pix, 56, 32, 6))

    def set_thumb(self, pix: QPixmap | None) -> None:
        """Vignette du media en cours (poster) : recadree 56x32, coins arrondis 6."""
        if pix is not None and not pix.isNull():
            self.thumb.setPixmap(rounded_pixmap(pix, 56, 32, 6))
        else:
            self._placeholder_thumb(self.title_label.text())

    def show_track(self, title: str, poster_pixmap: QPixmap | None = None) -> None:
        self.title_label.setText(title)
        if poster_pixmap is not None:
            self.set_thumb(poster_pixmap)
        else:
            self._placeholder_thumb(title)
        self.setVisible(True)
