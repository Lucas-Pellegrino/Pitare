"""Splashscreen de demarrage : explique ce que Pitare fait au lancement.

Phases affichees (voir app.main) : demarrage -> daemon -> lecteur mpv
(telechargement au premier lancement) -> interface -> pret.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QSplashScreen

from ..i18n import tr
from .tokens import ACCENT, tokens

SPLASH_SIZE = (520, 320)


def _splash_pixmap(accent: str) -> QPixmap:
    w, h = SPLASH_SIZE
    pix = QPixmap(w, h)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    t = tokens("dark", accent)
    grad = QLinearGradient(0, 0, w, h)
    grad.setColorAt(0.0, QColor(t["bg"]))
    grad.setColorAt(1.0, QColor(t["bg_rail"]))
    p.fillRect(pix.rect(), grad)
    # pastille logo avec halo doux
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(accent))
    p.setOpacity(0.25)
    p.drawRoundedRect(w // 2 - 38, 52, 76, 76, 18, 18)
    p.setOpacity(1.0)
    p.drawRoundedRect(w // 2 - 34, 56, 68, 68, 16, 16)
    p.setPen(QColor(255, 255, 255))
    p.setFont(QFont("DejaVu Sans", 30, QFont.Weight.Bold))
    p.drawText(w // 2 - 34, 56, 68, 68, Qt.AlignmentFlag.AlignCenter, "P")
    p.setPen(QColor(t["text"]))
    p.setFont(QFont("DejaVu Sans", 24, QFont.Weight.Bold))
    p.drawText(0, 150, w, 34, Qt.AlignmentFlag.AlignCenter, tr("app.title"))
    p.setPen(QColor(t["muted"]))
    p.setFont(QFont("DejaVu Sans", 12))
    p.drawText(0, 188, w, 22, Qt.AlignmentFlag.AlignCenter, tr("splash.subtitle"))
    # barre de progression fine en bas (fond rail, le remplissage arrivera par-dessus)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(t["surface_2"]))
    p.drawRoundedRect(60, h - 34, w - 120, 4, 2, 2)
    p.end()
    return pix


class Splash(QSplashScreen):
    """QSplashScreen avec message de phase (en bas, sobre)."""

    def __init__(self, app: QApplication, accent: str = ACCENT[600]) -> None:
        super().__init__(_splash_pixmap(accent))
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.show()
        app.processEvents()

    def show_message(self, text: str) -> None:
        self.showMessage(text, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter, QColor(tokens("dark")["muted"]))
        QApplication.instance().processEvents()
