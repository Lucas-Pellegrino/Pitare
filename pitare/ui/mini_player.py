"""Mini-lecteur persistant en bas de fenetre (seek, pause, volume, file suivante)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr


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

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("miniPlayer")
        self.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(10)

        self.title_label = QLabel("")
        self.title_label.setObjectName("subtitle")
        layout.addWidget(self.title_label, 1)

        self.prev_btn = QPushButton("\u23EE")
        self.prev_btn.setObjectName("secondary")
        self.play_btn = QPushButton("\u23F8")
        self.next_btn = QPushButton("\u23ED")
        self.next_btn.setObjectName("secondary")
        self.prev_btn.clicked.connect(self.prev_clicked)
        self.play_btn.clicked.connect(self.play_pause_clicked)
        self.next_btn.clicked.connect(self.next_clicked)
        layout.addWidget(self.prev_btn)
        layout.addWidget(self.play_btn)
        layout.addWidget(self.next_btn)

        self.time_label = QLabel("0%")
        self.time_label.setObjectName("subtitle")
        self.progress = QSlider(Qt.Orientation.Horizontal)
        self.progress.setRange(0, 1000)
        self.progress.sliderReleased.connect(self._on_seek)
        layout.addWidget(self.progress, 2)
        layout.addWidget(self.time_label)

        self.vol = QSlider(Qt.Orientation.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(80)
        self.vol.setMaximumWidth(90)
        self.vol.valueChanged.connect(self.volume_changed)
        layout.addWidget(QLabel("\U0001F50A"))
        layout.addWidget(self.vol)

        self.speed = QComboBox()
        for s in (0.5, 0.75, 1.0, 1.25, 1.5, 2.0):
            self.speed.addItem(f"{s:g}x", s)
        self.speed.setCurrentIndex(2)  # 1x
        self.speed.currentIndexChanged.connect(self._on_speed)
        self.speed.setMaximumWidth(70)
        layout.addWidget(self.speed)

        self.fs_btn = QPushButton("\u26F6")
        self.fs_btn.setObjectName("secondary")
        self.fs_btn.setToolTip(tr("mini.fullscreen"))
        self.fs_btn.clicked.connect(self.fullscreen_clicked)
        layout.addWidget(self.fs_btn)

        self.queue_btn = QPushButton("☰ 0")
        self.queue_btn.setObjectName("secondary")
        self.queue_btn.setToolTip(tr("mini.queue"))
        self.queue_btn.clicked.connect(self.queue_clicked)
        layout.addWidget(self.queue_btn)

        self.stop_btn = QPushButton(tr("stop"))
        self.stop_btn.setObjectName("danger")
        self.stop_btn.clicked.connect(self.stop_clicked)
        layout.addWidget(self.stop_btn)

        self._dragging = False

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
        self.play_btn.setText("\u23F8" if playing else "\u25B6")

    def set_queue_count(self, n: int) -> None:
        self.queue_btn.setText(f"☰ {n}")
