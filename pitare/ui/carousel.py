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

import time

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QListWidget

from .thumbnails import CARD_SIZE

# Cards dynamiques (grilles pleine largeur) : la largeur de card est calculée depuis la
# largeur du viewport, clampée dans [CARD_MIN_W, CARD_MAX_W], ratio 2:3 conservé.
CARD_MIN_W = 200
CARD_MAX_W = 300
CELL_PAD = 20  # cellule (gridSize) = card + 20 : gap visuel 16 entre cards, marge visuelle 8 de chaque côté


class CarouselList(QListWidget):
    """QListWidget carrousel (flow horizontal) dont le minimum horizontal est une carte,
    avec survol des cards via set_card_icon_fn.

    Mode « cards dynamiques » (set_dynamic_cards(True), grilles qui wrappent) : la taille
    des cards est recalculée à chaque resize pour remplir toute la largeur du viewport
    (plus de vide latéral), et card_size_changed(QSize) est émis quand elle change."""

    card_size_changed = Signal(QSize)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._card_icon_fn = None
        self._hover_item = None
        self._dynamic_cards = False
        self._card_size = CARD_SIZE
        self._refitting = False
        self._refit_times: list[float] = []  # garde-fou anti-oscillation (scrollbar <-> taille)
        self._last_refit_w = -1
        self.setMouseTracking(True)
        # la scrollbar verticale rétrécit le viewport sans resize du widget
        self.verticalScrollBar().rangeChanged.connect(lambda *_: self._refit())

    def set_dynamic_cards(self, on: bool) -> None:
        """Active/désactive le redimensionnement des cards à la largeur du viewport."""
        if self._dynamic_cards == on:
            return
        self._dynamic_cards = on
        if not on:
            self.setGridSize(QSize())  # carrousel : retour au pitch iconSize + spacing
            self._set_card_size(CARD_SIZE)
        self._refit()

    def card_size(self) -> QSize:
        """Taille courante des cards (CARD_SIZE si le mode dynamique est off)."""
        return self._card_size

    def _set_card_size(self, size: QSize) -> None:
        if size == self._card_size:
            return
        self._card_size = size
        self.setIconSize(size)
        # gridSize = cell : pitch exact (n*cell <= viewport), icône centrée dans la
        # cellule -> marge visuelle de CELL_PAD/2 de chaque côté, gap de 16 entre cards
        self.setGridSize(size + QSize(CELL_PAD, CELL_PAD))
        self.card_size_changed.emit(size)

    def _compute_card_size(self, w: int) -> QSize:
        # w = largeur effective (cf. _effective_width) ; avec gridSize posé, QListView
        # IconMode wrappe si n*cell >= w (mesuré offscreen, wrap strict) : on calcule
        # la card pour que n*cell remplisse la largeur (gap résiduel < 1 cellule),
        # cell = card + CELL_PAD.
        w = max(1, w - 1)  # wrap strict : n*cell < viewport
        cols = max(1, w // (CARD_MIN_W + CELL_PAD))
        cols = max(cols, -(-w // (CARD_MAX_W + CELL_PAD)))  # assez de colonnes pour rester <= max
        cw = w // cols - CELL_PAD
        cw = max(CARD_MIN_W, min(CARD_MAX_W, cw))
        return QSize(cw, round(cw * 267 / 200))

    def _effective_width(self) -> int:
        """Largeur de layout réelle du QListView IconMode (mesuré offscreen 2026-12-13) :
        le wrap se fait selon viewport - largeur de la scrollbar verticale MÊME quand elle
        est cachée (policy AsNeeded) : cols = (eff - 1) // gridSize.width(). On réserve
        cette largeur pour ne pas perdre une colonne (gap d'une cellule entière à droite).
        Quand la scrollbar est visible, le viewport l'exclut déjà : rien à retrancher,
        et la largeur effective ne dépend plus de la visibilité -> pas d'oscillation."""
        w = self.viewport().width()
        sb = self.verticalScrollBar()
        if (self.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
                and not sb.isVisible()):
            w -= sb.sizeHint().width()
        return max(1, w)

    def _refit(self) -> None:
        if not self._dynamic_cards or self._refitting:
            return
        w = self._effective_width()
        now = time.monotonic()
        self._refit_times = [t for t in self._refit_times if now - t < 0.5]
        big_change = abs(w - self._last_refit_w) > 8
        if not big_change and len(self._refit_times) >= 8:
            return  # oscillation scrollbar <-> taille : on garde la dernière taille
        self._refit_times.append(now)
        self._last_refit_w = w
        self._refitting = True  # setIconSize relayout -> rangeChanged : pas de récursion
        try:
            self._set_card_size(self._compute_card_size(w))
        finally:
            self._refitting = False

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._refit()

    def showEvent(self, event) -> None:
        # un onglet caché (page détail) ne reçoit pas resizeEvent : au retour,
        # recalculer la taille des cards (lignes sinon incomplètes)
        super().showEvent(event)
        self._refit()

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
