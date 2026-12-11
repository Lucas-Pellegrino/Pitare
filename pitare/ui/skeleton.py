"""Skeletons shimmer (pattern Facebook/LinkedIn/Netflix) pour les états de chargement.

ShimmerCard : carte 2:3 (CARD_SIZE) gris arrondie avec une bande claire qui traverse
en boucle (1.4 s). En offscreen (tests/captures) ou reduced-motion : pas d'anim, statique.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Property, QPropertyAnimation, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPalette
from PySide6.QtWidgets import QHBoxLayout, QWidget

from .thumbnails import CARD_SIZE

SHIMMER_MS = 1400


class ShimmerCard(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(CARD_SIZE)
        self._phase = 0.0
        self._anim: QPropertyAnimation | None = None
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            self._anim = QPropertyAnimation(self, b"phase", self)
            self._anim.setDuration(SHIMMER_MS)
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(1.0)
            self._anim.setLoopCount(-1)  # boucle infinie
            self._anim.start()

    def _get_phase(self) -> float:
        return self._phase

    def _set_phase(self, v: float) -> None:
        self._phase = v
        self.update()

    phase = Property(float, _get_phase, _set_phase)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        base = self.palette().color(QPalette.ColorRole.Window).lighter(108)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 14, 14)
        p.fillPath(path, base)
        # bande shimmer qui traverse de gauche à droite
        w = self.width()
        x = -w + self._phase * 2.0 * w
        g = QLinearGradient(x, 0, x + w * 0.45, 0)
        hi = base.lighter(135)
        g.setColorAt(0.0, QColor(hi.red(), hi.green(), hi.blue(), 0))
        g.setColorAt(0.5, QColor(hi.red(), hi.green(), hi.blue(), 90))
        g.setColorAt(1.0, QColor(hi.red(), hi.green(), hi.blue(), 0))
        p.fillPath(path, g)
        p.end()


def skeleton_row(n: int = 8, parent=None) -> QWidget:
    """Une rangée horizontale de n cartes skeleton."""
    w = QWidget(parent)
    row = QHBoxLayout(w)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(16)
    for _ in range(n):
        row.addWidget(ShimmerCard(w))
    row.addStretch(1)
    return w
