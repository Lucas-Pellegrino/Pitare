"""Animations d'apparition centralisées (durées MOTION, easing OutCubic).

`animations_enabled()` = False si reduce_motion (settings) OU plateforme offscreen
(tests/captures déterministes, aucun effet graphique animé). En offscreen, les helpers
positional (slide_in/slide_out) posent directement la géométrie finale.

Règle de sécurité (bug 6fa0e2f) : jamais de QGraphicsEffect sur un enfant positionné
manuellement hors layout -> le volet filtres animé en `geometry` (slide), jamais en opacité.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRect
from PySide6.QtWidgets import QApplication, QWidget

from .tokens import MOTION

REDUCE_PROP = "pitare.reduce_motion"


def set_reduce_motion(flag: bool) -> None:
    """Posé par MainWindow/app depuis settings.reduce_motion (QApplication property)."""
    app = QApplication.instance()
    if app is not None:
        app.setProperty(REDUCE_PROP, bool(flag))


def animations_enabled() -> bool:
    """False si reduce_motion OU offscreen (tests/captures sans animation)."""
    app = QApplication.instance()
    if app is None:
        return False
    if app.property(REDUCE_PROP):
        return False
    return app.platformName() != "offscreen"


def slide_in(widget: QWidget, target: QRect, from_dx: int = 24, dur: int | None = None,
             keep: list | None = None) -> QPropertyAnimation | None:
    """Glisse `widget` depuis target.x()+from_dx jusqu'à `target` (volet latéral).
    En offscreen/reduce_motion : géométrie finale posée immédiatement."""
    if not animations_enabled():
        widget.setGeometry(target)
        return None
    d = MOTION["pop_in"] if dur is None else dur
    start = QRect(target)
    start.moveLeft(target.x() + from_dx)
    widget.setGeometry(start)
    anim = QPropertyAnimation(widget, b"geometry", widget)
    anim.setDuration(d)
    anim.setStartValue(start)
    anim.setEndValue(target)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.start()
    if keep is not None:
        keep.append(anim)  # garder la ref vivante
    return anim


def slide_out(widget: QWidget, to_x: int, on_done, dur: int | None = None,
              keep: list | None = None) -> QPropertyAnimation | None:
    """Glisse `widget` vers la droite (to_x) puis appelle on_done (ex. setVisible(False))."""
    if not animations_enabled():
        on_done()
        return None
    d = MOTION["pop_out"] if dur is None else dur
    start = widget.geometry()
    end = QRect(to_x, start.y(), start.width(), start.height())
    anim = QPropertyAnimation(widget, b"geometry", widget)
    anim.setDuration(d)
    anim.setStartValue(start)
    anim.setEndValue(end)
    anim.setEasingCurve(QEasingCurve.Type.InCubic)
    anim.finished.connect(on_done)
    anim.start()
    if keep is not None:
        keep.append(anim)
    return anim


def slide_down_from_top(widget: QWidget, target_y: int, from_dy: int = -16, dur: int | None = None,
                        keep: list | None = None) -> QPropertyAnimation | None:
    """Glisse `widget` depuis le haut (palette de commandes) jusqu'à target_y."""
    if not animations_enabled():
        g = widget.geometry()
        widget.move(g.x(), target_y)
        return None
    d = MOTION["pop_in"] if dur is None else dur
    g = widget.geometry()
    start = QRect(g.x(), target_y + from_dy, g.width(), g.height())
    end = QRect(g.x(), target_y, g.width(), g.height())
    widget.setGeometry(start)
    anim = QPropertyAnimation(widget, b"geometry", widget)
    anim.setDuration(d)
    anim.setStartValue(start)
    anim.setEndValue(end)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.start()
    if keep is not None:
        keep.append(anim)
    return anim
