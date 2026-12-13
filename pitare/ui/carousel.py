"""QListWidget de cards : carrousel horizontal (LeftToRight, wrap off) ou grille
qui wrappe en lignes (LeftToRight + wrap on, row-major).

En mode carrousel, un QListView en flow LeftToRight sans wrap a un
minimumSizeHint egal a la largeur TOTALE de la ligne : ce minimum remonte au
QScrollArea, puis au QStackedWidget, puis a la fenetre (largeur min enorme ->
contenu qui deborde jusqu'au prochain resize). On ramene le minimum a une carte.

Hover des cards : set_card_icon_fn(fn) avec fn(item, hover: bool) recompose
l'icône de la card (typiquement compose_card(..., hover=hover, meta=card_meta(r))).
Au survol d'un item, l'ancien est restauré (hover=False) et le nouveau recomposé
(hover=True) ; à la sortie de la grille, tout est restauré.
"""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QListWidget


class CarouselList(QListWidget):
    """QListWidget carrousel (flow horizontal) dont le minimum horizontal est une carte,
    avec survol des cards via set_card_icon_fn."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._card_icon_fn = None
        self._hover_item = None
        self.setMouseTracking(True)

    def set_card_icon_fn(self, fn) -> None:
        """fn(item, hover) recompose l'icône de la card au survol / à la sortie."""
        self._card_icon_fn = fn

    def set_hover(self, item) -> None:
        """Survol : restaure l'ancien item (hover=False), recompose le nouveau (hover=True)."""
        if item is self._hover_item:
            return
        old = self._hover_item
        self._hover_item = item
        if self._card_icon_fn is not None:
            if old is not None:
                self._card_icon_fn(old, False)
            if item is not None:
                self._card_icon_fn(item, True)

    def clear(self) -> None:
        # les items vont être détruits : on oublie le hover sans rappeler la fn dessus
        self._hover_item = None
        super().clear()

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        self.set_hover(self.itemAt(pos))

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self.set_hover(None)

    def minimumSizeHint(self) -> QSize:
        icon = self.iconSize()
        return QSize(icon.width() + 40, icon.height() + 40)
