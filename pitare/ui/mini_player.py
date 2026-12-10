"""Mini-lecteur Nocturne : barre flottante (ombre vers le haut), icônes SVG,
tooltips et noms accessibles sur tous les boutons."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QWidget,
)

from ..i18n import tr
from . import icons as ui_icons
from .theme import shadow
from .tokens import tokens


class MiniPlayer(QWidget):
    play_pause_clicked = Signal()
    stop_clicked = Signal()
    next_clicked = Signal()
    prev_clicked = Signal()
    seeked = Signal(float)
    volume_changed = Signal(int)
    speed_changed = Signal(float)
    fullscreen_clicked = Signal()
    queue_clicked = Signal()

    def __init__(self, theme: str = "dark") -> None:
        super().__init__()
        self._theme = theme
        t = tokens(theme)
        self.setObjectName("miniPlayer")
        shadow(self, level=3, dy=-4)  # ombre portée vers le haut
        self.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(10)

        self.title_label = QLabel("")
        self.title_label.setObjectName("subtitle")
        layout.addWidget(self.title_label, 1)

        self.prev_btn = QPushButton()
        self.prev_btn.setObjectName("secondary")
        self.prev_btn.setIcon(ui_icons.icon("skip-back", 16, t["text"]))
        self.prev_btn.setToolTip(tr("mini.prev"))
        self.prev_btn.setAccessibleName(tr("mini.prev"))
        self.prev_btn.clicked.connect(self.prev_clicked)

        self.play_btn = QPushButton()
        self.play_btn.setIcon(ui_icons.icon("play", 20, "#FFFFFF"))
        self.play_btn.setToolTip(tr("mini.play"))
        self.play_btn.setAccessibleName(tr("mini.play"))
        self.play_btn.clicked.connect(self.play_pause_clicked)

        self.next_btn = QPushButton()
        self.next_btn.setObjectName("secondary")
        self.next_btn.setIcon(ui_icons.icon("skip-fwd", 16, t["text"]))
        self.next_btn.setToolTip(tr("mini.next"))
        self.next_btn.setAccessibleName(tr("mini.next"))
        self.next_btn.clicked.connect(self.next_clicked)

        layout.addWidget(self.prev_btn)
        layout.addWidget(self.play_btn)
        layout.addWidget(self.next_btn)

        self.time_label = QLabel("0%")
        self.time_label.setObjectName("subtitle")
        self.progress = QSlider(Qt.Orientation.Horizontal)
        self.progress.setRange(0, 1000)
        self.progress.setAccessibleName(tr("mini.seek") if tr("mini.seek") != "mini.seek" else "Seek")
        self.progress.sliderReleased.connect(self._on_seek)
        layout.addWidget(self.progress, 2)
        layout.addWidget(self.time_label)

        self.vol = QSlider(Qt.Orientation.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(80)
        self.vol.setMaximumWidth(90)
        self.vol.setToolTip(tr("mini.volume"))
        self.vol.setAccessibleName(tr("mini.volume"))
        self.vol.valueChanged.connect(self.volume_changed)
        self.vol.valueChanged.connect(lambda v: self.vol_label.setText(f"{v}%"))
        vol_icon = QLabel()
        vol_icon.setPixmap(ui_icons.pixmap("volume", 18, t["muted"]))
        layout.addWidget(vol_icon)
        layout.addWidget(self.vol)
        self.vol_label = QLabel(f"{self.vol.value()}%")
        self.vol_label.setObjectName("subtitle")
        self.vol_label.setFixedWidth(38)
        layout.addWidget(self.vol_label)

        self.speed = QComboBox()
        for s in (0.5, 0.75, 1.0, 1.25, 1.5, 2.0):
            self.speed.addItem(f"{s:g}x", s)
        self.speed.setCurrentIndex(2)  # 1x
        self.speed.currentIndexChanged.connect(self._on_speed)
        self.speed.setMaximumWidth(70)
        self.speed.setToolTip(tr("mini.speed"))
        self.speed.setAccessibleName(tr("mini.speed"))
        layout.addWidget(self.speed)

        self.fs_btn = QPushButton()
        self.fs_btn.setObjectName("secondary")
        self.fs_btn.setIcon(ui_icons.icon("maximize", 16, t["text"]))
        self.fs_btn.setToolTip(tr("mini.fullscreen"))
        self.fs_btn.setAccessibleName(tr("mini.fullscreen"))
        self.fs_btn.clicked.connect(self.fullscreen_clicked)
        layout.addWidget(self.fs_btn)

        self.queue_btn = QPushButton("0")
        self.queue_btn.setObjectName("secondary")
        self.queue_btn.setIcon(ui_icons.icon("list", 16, t["text"]))
        self.queue_btn.setToolTip(tr("mini.queue"))
        self.queue_btn.setAccessibleName(tr("mini.queue"))
        self.queue_btn.clicked.connect(self.queue_clicked)
        layout.addWidget(self.queue_btn)

        self.stop_btn = QPushButton(tr("stop"))
        self.stop_btn.setObjectName("danger")
        self.stop_btn.setIcon(ui_icons.icon("stop", 12, "#FFFFFF"))
        self.stop_btn.setToolTip(tr("stop"))
        self.stop_btn.setAccessibleName(tr("stop"))
        self.stop_btn.clicked.connect(self.stop_clicked)
        layout.addWidget(self.stop_btn)

        self._dragging = False

    def set_theme(self, theme: str) -> None:
        """Recolore les icônes au changement de thème."""
        self._theme = theme
        t = tokens(theme)
        self.prev_btn.setIcon(ui_icons.icon("skip-back", 16, t["text"]))
        self.next_btn.setIcon(ui_icons.icon("skip-fwd", 16, t["text"]))
        self.fs_btn.setIcon(ui_icons.icon("maximize", 16, t["text"]))
        self.queue_btn.setIcon(ui_icons.icon("list", 16, t["text"]))

    def _on_seek(self) -> None:
        self.seeked.emit(self.progress.value() / 10.0)

    def _on_speed(self) -> None:
        self.speed_changed.emit(float(self.speed.currentData()))

    def show_track(self, title: str) -> None:
        self.title_label.setText(title)
        self.progress.setValue(0)
        self.setVisible(True)

    def set_progress(self, percent: float) -> None:
        """Progression du buffer daemon (0..1) : alimente le slider de chargement."""
        self.progress.setValue(int(percent * 10))

    @staticmethod
    def _fmt(seconds: float) -> str:
        s = int(seconds or 0)
        return f"{s // 60:02d}:{s % 60:02d}"

    def set_time(self, pos: float, dur: float) -> None:
        """Temps absolus de lecture mpv (time-pos / duration)."""
        self.time_label.setText(f"{self._fmt(pos)} / {self._fmt(dur)}")

    def set_position(self, ratio: float) -> None:
        """Position de lecture (0..1) sans declencher le signal seeked."""
        self.progress.blockSignals(True)
        self.progress.setValue(int(ratio * 1000))
        self.progress.blockSignals(False)

    def set_playing(self, playing: bool) -> None:
        name = "pause" if playing else "play"
        self.play_btn.setIcon(ui_icons.icon(name, 20, "#FFFFFF"))
        tip = tr("mini.pause") if playing else tr("mini.play")
        self.play_btn.setToolTip(tip)
        self.play_btn.setAccessibleName(tip)

    def set_queue_count(self, n: int) -> None:
        self.queue_btn.setText(str(n))
