"""Carrousel horizontal de cartes.

Un QListView en flow LeftToRight sans wrap a un minimumSizeHint egal a la
largeur TOTALE de la ligne : ce minimum remonte au QScrollArea, puis au
QStackedWidget, puis a la fenetre (largeur min enorme -> contenu qui deborde
jusqu'au prochain resize). On ramene le minimum a une seule carte.
"""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QListWidget


class CarouselList(QListWidget):
    """QListWidget carrousel (flow horizontal) dont le minimum horizontal est une carte."""

    def minimumSizeHint(self) -> QSize:
        icon = self.iconSize()
        return QSize(icon.width() + 40, icon.height() + 40)
