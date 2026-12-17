"""Skeletons shimmer (pattern Facebook/LinkedIn/Netflix) pour les états de chargement.

ShimmerCard : carte 2:3 (CARD_SIZE) gris arrondie avec une bande claire qui traverse
en boucle (MOTION['shimmer'], 1.8 s). En offscreen (tests/captures) ou reduce_motion :
pas d'anim, statique.
"""

from __future__ import annotations

from PySide6.QtCore import Property, QPropertyAnimation, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPalette
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QWidget

from .card_grid import GAP, card_height, grid_metrics
from .thumbnails import CARD_SIZE


class ShimmerCard(QWidget):
    def __init__(self, size: QSize | None = None, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(size or CARD_SIZE)
        self._phase = 0.0
        self._anim: QPropertyAnimation | None = None
        from . import motion
        from .tokens import MOTION

        self._motion = motion
        self._motion_dur = MOTION["shimmer"]
        # l'anim ne démarre que sur set_animating(True) (visibilité pilotée par SkeletonGrid)

    def set_animating(self, on: bool) -> None:
        """Démarre/arrête la boucle shimmer (appelé selon la visibilité de la grille)."""
        if not self._motion.animations_enabled():  # offscreen / reduce_motion -> pas d'anim
            return
        if on and (self._anim is None or self._anim.state() != QPropertyAnimation.State.Running):
            if self._anim is None:
                self._anim = QPropertyAnimation(self, b"phase", self)
                self._anim.setDuration(self._motion_dur)  # 1.5-2 s (recherche 2026)
                self._anim.setStartValue(0.0)
                self._anim.setEndValue(1.0)
                self._anim.setLoopCount(-1)  # boucle infinie
            self._anim.start()
        elif not on and self._anim is not None:
            self._anim.stop()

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
        row.addWidget(ShimmerCard(CARD_SIZE, w))
    row.addStretch(1)
    return w


class SkeletonGrid(QWidget):
    """Grille de skeletons qui épouse la CardGrid réelle de l'onglet : mêmes colonnes
    et même taille de carte (grid_metrics partagé avec CardGrid._reflow), sur `rows`
    rangées. Recalculée au resize/show pour suivre la largeur de la fenêtre."""

    def __init__(self, grid, rows: int = 2, parent=None) -> None:
        super().__init__(parent)
        self._grid = grid
        self._rows = rows
        self._cols = 0
        self._lay = QGridLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(GAP)
        self._cards: list[ShimmerCard] = []
        self._refill()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # après le reflow de la CardGrid (même cycle de resize : le skeleton est
        # ajouté avant la grille dans le layout, son event arrive en premier)
        QTimer.singleShot(0, self._refill)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._refill()
        QTimer.singleShot(0, self._refill)  # après le 1er layout (largeur connue)
        for c in self._cards:
            c.set_animating(True)  # shimmer uniquement tant que la grille est visible

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        for c in self._cards:
            c.set_animating(False)  # plus d'animations en boucle hors chargement

    def _refill(self) -> None:
        # même calcul que la CardGrid réelle (grid_metrics partagé sur la même
        # largeur utile) : mêmes colonnes et même taille de carte
        cols, card_w = grid_metrics(self._grid.available_width())
        self._cols = cols
        card = QSize(card_w, card_height(card_w))
        n = cols * self._rows
        if len(self._cards) == n and self._cards and self._cards[0].size() == card:
            return
        for c in self._cards:
            self._lay.removeWidget(c)
            c.deleteLater()
        self._cards = []
        for i in range(n):
            c = ShimmerCard(card, self)
            c.set_animating(self.isVisible())
            self._cards.append(c)
            self._lay.addWidget(c, i // cols, i % cols)
