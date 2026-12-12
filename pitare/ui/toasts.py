"""Pile de toasts Nocturne : icône sémantique, carte surface avec ombre portée (niveau 4),
fade in/out de 180 ms. Ancrée en haut à droite de la fenêtre."""

from __future__ import annotations

from PySide6 import Shiboken
from PySide6.QtCore import QEvent, QPropertyAnimation, Qt, QTimer
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from . import icons as ui_icons
from . import motion
from .theme import shadow
from .tokens import MOTION, tokens

# kind -> (icône, clé de couleur sémantique dans les tokens)
KIND = {
    "info": ("info", "accent_text"),
    "success": ("check", "ok"),
    "error": ("alert", "danger"),
    "warn": ("alert", "warn"),
}


class ToastStack(QWidget):
    def __init__(self, parent: QWidget, theme: str = "dark") -> None:
        super().__init__(parent)
        self._theme = theme
        self.setObjectName("toastStack")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._anims: list[QPropertyAnimation] = []
        self.setVisible(False)
        parent.installEventFilter(self)  # repositionne les toasts au resize de la fenetre

    def eventFilter(self, obj, event) -> bool:
        if obj is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self.resize_to_parent()
        # pause de l'auto-dismiss quand la souris survole le toast (Material 3)
        timer = getattr(obj, "_toast_timer", None)
        if timer is not None:
            if event.type() == QEvent.Type.Enter and timer.isActive():
                obj._toast_remaining = timer.remainingTime()  # remainingTime() == -1 une fois stoppé
                timer.stop()
            elif event.type() == QEvent.Type.Leave and not timer.isActive():
                remaining = getattr(obj, "_toast_remaining", 0)
                if remaining > 0:
                    timer.start(remaining)
        return super().eventFilter(obj, event)

    def set_theme(self, theme: str) -> None:
        self._theme = theme

    def push(self, message: str, kind: str = "info", timeout_ms: int = 4000,
             action=None, action_label: str | None = None) -> None:
        """Empile un toast. Si `action` est fourni, le corps devient un bouton cliquable
        (texte = action_label) qui exécute l'action puis ferme le toast."""
        t = tokens(self._theme)
        icon_name, color_key = KIND.get(kind, KIND["info"])

        outer = QWidget(self)  # ombre portée
        shadow(outer, level=4)
        toast = QWidget(outer)  # carte + fade
        toast.setObjectName("toast")
        toast.setGeometry(0, 0, 360, 10)
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(8, 0, 8, 8)  # marge pour l'ombre
        outer_layout.addWidget(toast)

        vbox = QVBoxLayout(toast)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)
        row = QHBoxLayout()
        vbox.addLayout(row)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(ui_icons.pixmap(icon_name, 18, t[color_key]))
        row.addWidget(ic)
        if action is not None:
            label = QPushButton(action_label or message)
            label.setObjectName("toastAction")
            label.setCursor(Qt.CursorShape.PointingHandCursor)
            label.setToolTip(message)
            label.setFlat(True)
            row.addWidget(label, 1)
            label.clicked.connect(lambda _=False, o=outer, a=action: (a(), self._fade_out(o)))
        else:
            label = QLabel(message)
            label.setWordWrap(True)
            row.addWidget(label, 1)
        close = QPushButton()
        close.setObjectName("toastClose")
        close.setIcon(ui_icons.icon("x", 12, t["muted"]))
        close.setFixedSize(20, 20)
        close.setAccessibleName(tr("toast.close"))
        row.addWidget(close)

        self._layout.addWidget(outer)
        close.clicked.connect(lambda _=False, o=outer: self._fade_out(o))
        outer.installEventFilter(self)  # pause de l'auto-dismiss au survol
        if action is not None:
            timeout_ms = 0  # un toast avec action ne disparaît jamais seul (Material 3)
        if timeout_ms > 0:
            # barre de progression fine en bas du toast, déplétée en sync avec le timer
            # d'auto-dismiss (pause au survol incluse) — Material 3 / recherche 2026
            prog = QProgressBar(toast)
            prog.setObjectName("toastProgress")
            prog.setRange(0, timeout_ms)
            prog.setValue(timeout_ms)
            prog.setTextVisible(False)
            prog.setFixedHeight(2)
            vbox.addWidget(prog)
            tick = QTimer(outer)
            tick.setInterval(50)
            tick.timeout.connect(lambda o=outer, p=prog: self._tick_progress(o, p))
            tick.start()
            outer._toast_prog_timer = tick
            t = QTimer(outer)
            t.setSingleShot(True)
            t.timeout.connect(lambda o=outer: self._fade_out(o))
            t.start(timeout_ms)
            outer._toast_timer = t  # ref + gestion pause au survol

        self.setVisible(True)
        self.resize_to_parent()

        # fade in sur la carte (l'ombre reste sur le wrapper) — SEULEMENT si la
        # stack est visible ET animations actives (jamais en offscreen / reduce_motion) :
        # un QGraphicsOpacityEffect créé fenêtre cachée (toast poussé pendant le splash)
        # laisse la carte se rendre SANS ses enfants au premier affichage (barre vide).
        if self.isVisible() and motion.animations_enabled():
            eff = QGraphicsOpacityEffect(toast)
            toast.setGraphicsEffect(eff)
            anim = QPropertyAnimation(eff, b"opacity", toast)
            anim.setDuration(MOTION["base"])
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.start()
            self._anims.append(anim)

    def _fade_out(self, outer: QWidget) -> None:
        if outer is None or not Shiboken.isValid(outer) or outer.parent() is None:
            return
        toast = outer.findChild(QWidget, "toast")
        if toast is None:
            outer.deleteLater()
            self._sync_visibility()
            return
        eff = toast.graphicsEffect()
        if not isinstance(eff, QGraphicsOpacityEffect):
            outer.deleteLater()
            self._sync_visibility()
            return
        anim = QPropertyAnimation(eff, b"opacity", toast)
        anim.setDuration(MOTION["pop_out"])
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.finished.connect(outer.deleteLater)
        anim.finished.connect(self._sync_visibility)
        anim.start()
        self._anims.append(anim)

    def _tick_progress(self, outer, prog) -> None:
        """Déplète la barre de progression en sync avec le timer d'auto-dismiss
        (remainingTime si actif, _toast_remaining sinon -> la barre gèle au survol)."""
        timer = getattr(outer, "_toast_timer", None)
        if timer is not None and timer.isActive():
            prog.setValue(max(0, timer.remainingTime()))
        else:
            rem = getattr(outer, "_toast_remaining", 0)
            if rem > 0:
                prog.setValue(rem)

    def _sync_visibility(self) -> None:
        QTimer.singleShot(0, lambda: self.setVisible(self._layout.count() > 0))

    def resize_to_parent(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        avail = max(0, parent.width() - 24)
        w = min(380, max(160, avail))  # jamais plus large que parent-24
        w = min(w, avail)  # clamp dur : même un parent très étroit ne déborde pas
        self.setMaximumWidth(avail)  # setFixedWidth ci-dessous pose min=max=w
        self.setFixedWidth(w)
        x = parent.width() - w - 12
        self.move(max(12, x), 56)  # clamp à gauche, sous la top bar
        self.raise_()
        # La hauteur est ajustée au PROCHAIN cycle d'events : le sizeHint du layout
        # n'est recalculé qu'après traitement des LayoutRequest, un adjustSize()
        # synchrone ici garderait la hauteur d'avant le push -> toasts écrasés à ~0.
        QTimer.singleShot(0, self._fit_height)

    def _fit_height(self) -> None:
        """Hauteur exacte de la pile = sizeHint du layout (maintenant à jour)."""
        if not Shiboken.isValid(self):
            return
        self._layout.invalidate()
        self.adjustSize()
