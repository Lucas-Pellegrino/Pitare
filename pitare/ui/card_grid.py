"""CardGrid : grille de cards qui remplit exactement la largeur disponible.\r
\r
Implémentation délibérément simple et déterministe (2026-12-14, refonte demandée) :\r
un QScrollArea contenant un QWidget + QGridLayout. C'est NOUS qui plaçons chaque\r
carte dans une cellule (row, col) explicite — aucune dépendance au wrap interne de\r
QListView (dont la règle implicite causait des colonnes perdues / marges fantômes).\r
\r
- mode grille (set_grid_mode(True))  : colonnes = max de colonnes tenant dans la\r
  largeur, card = (avail - (cols-1)*gap) // cols, clampée [CARD_MIN_W, CARD_MAX_W].\r
- mode carrousel (défaut) : une seule ligne horizontale scrollable, cards fixes\r
  CARD_SIZE.\r
\r
Les items restent des QListWidgetItem (holders de données) ; chaque item est\r
enveloppé dans un proxy qui met à jour la carte dès que item.setIcon() est appelé\r
(les sites recomposent l'icône au survol / à l'arrivée des vignettes / au rethème\r
via set_card_icon_fn + appels directs).\r
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QGridLayout, QLabel, QListView, QListWidgetItem, QScrollArea,
                               QWidget)

from .thumbnails import CARD_SIZE

CARD_MIN_W = 200
CARD_MAX_W = 300
GAP = 16  # espacement entre cards (et marge visuelle = 0 : la card occupe toute sa cellule)


def card_height(card_w: int) -> int:
    return round(card_w * 267 / 200)


def grid_metrics(avail: int) -> tuple[int, int]:
    """Calcul unique partagé CardGrid/SkeletonGrid : (colonnes, largeur de carte).

    cols = min(avail // (CARD_MIN_W+GAP), ceil(avail / (CARD_MAX_W+GAP))) puis
    card_w = (avail - (cols-1)*GAP) // cols, clampée [CARD_MIN_W, CARD_MAX_W].
    """
    cols = max(1, avail // (CARD_MIN_W + GAP))
    cols = min(cols, max(1, -(-avail // (CARD_MAX_W + GAP))))  # card <= MAX
    card_w = (avail - (cols - 1) * GAP) // cols
    card_w = max(CARD_MIN_W, min(CARD_MAX_W, card_w))
    return cols, card_w


class CardItem(QListWidgetItem):
    """QListWidgetItem d'une CardGrid : setIcon rafraîchit aussi la QLabel Card associée.

    Les sites tiennent l'item BRUT (pas le proxy) et recomposent l'icône via
    item.setIcon (rendu initial, arrivée des vignettes, rethème, refit) : sans ce
    lien, la carte visible ne se mettait à jour qu'au hover (chemin proxy) ou au
    resize — les cards restaient grises au changement de page (vu 2026-12-14).
    """

    _card: "Card | None" = None

    def setIcon(self, icon: QIcon) -> None:
        super().setIcon(icon)
        if self._card is not None:
            self._card.refresh_pixmap()


class _CardItemProxy:
    """Façade QListWidgetItem d'une carte : setIcon/setData/... délégués à l'item\r
    réel, et setIcon rafraîchit en plus le pixmap de la carte."""

    def __init__(self, item: QListWidgetItem, card: "Card"):
        self._item = item
        self._card = card

    def data(self, role):
        return self._item.data(role)

    def setData(self, role, value):
        self._item.setData(role, value)

    def icon(self) -> QIcon:
        return self._item.icon()

    def setIcon(self, icon: QIcon):
        self._item.setIcon(icon)
        self._card.refresh_pixmap()

    def setSizeHint(self, size: QSize):
        self._item.setSizeHint(size)

    def sizeHint(self) -> QSize:
        return self._item.sizeHint()

    def setToolTip(self, text: str):
        self._item.setToolTip(text)
        self._card.setToolTip(text)

    def toolTip(self) -> str:
        return self._item.toolTip()

    def text(self) -> str:
        return self._item.text()

    def setText(self, text: str):
        self._item.setText(text)


class Card(QLabel):
    """Une carte = QLabel plein cadre (le pixmap composé contient déjà titre + badges)."""

    def __init__(self, grid: "CardGrid", proxy: _CardItemProxy):
        super().__init__(grid.inner_widget())
        self._grid = grid
        self._proxy = proxy
        self.setObjectName("cardGridCard")
        self.setFixedSize(grid.card_size())
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_ctx)
        self.refresh_pixmap()

    def refresh_pixmap(self):
        icon = self._proxy.icon()
        if icon.isNull():
            return
        dpr = self.devicePixelRatioF()
        target = self.contentsRect().size()
        if target.isEmpty():
            return
        pix = icon.pixmap(QSize(int(target.width() * dpr), int(target.height() * dpr)))
        self.setPixmap(pix.scaled(target.width(), target.height(),
                                   Qt.AspectRatioMode.IgnoreAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation))

    def resize_card(self, size: QSize):
        self.setFixedSize(size)
        self.refresh_pixmap()

    def enterEvent(self, event):
        super().enterEvent(event)
        self._grid.set_hover(self._proxy, True)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._grid.set_hover(self._proxy, False)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self._grid._activate(self._proxy, activated=False)
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._grid._activate(self._proxy, activated=True)
            return
        if self._grid.move_focus(self._proxy, event.key()):
            return
        super().keyPressEvent(event)

    def _on_ctx(self, pos):
        self._grid._card_context_menu(self, pos)


class CardGrid(QScrollArea):
    """Grille de cards pleine largeur (mode grille) ou carrousel horizontal (défaut)."""

    clicked = Signal(object)          # _CardItemProxy
    itemClicked = Signal(object)    # alias de clicked (compat QListWidget)
    itemActivated = Signal(object)  # _CardItemProxy
    card_size_changed = Signal(QSize)
    # signal conservé pour compatibilité (menu contextuel) : pos en coordonnées viewport
    customContextMenuRequested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("cardGrid")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QScrollArea.Shape.NoFrame)

        self._inner = QWidget()
        self._inner.setObjectName("cardGridInner")
        self._lay = QGridLayout(self._inner)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setHorizontalSpacing(GAP)
        self._lay.setVerticalSpacing(GAP)
        self._lay.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setWidget(self._inner)

        self._items: list[_CardItemProxy] = []
        self._cards: list[Card] = []
        self._current = -1
        self._card_icon_fn = None
        self._hover_item = None
        self._grid_mode = False
        self._columns = 1  # nb de colonnes visuelles (mis à jour dans _reflow, sert aux flèches haut/bas)
        self._card_size = CARD_SIZE
        # attributs façade (policies/flow) lus par les tests
        self._flow = QListView.Flow.LeftToRight
        self._wrapping = False
        self._icon_size = CARD_SIZE
        self._spacing = GAP
        self._dd_mode = QListView.DragDropMode.NoDragDrop

        self.verticalScrollBar().rangeChanged.connect(lambda *_: self._reflow())
        self.horizontalScrollBar().rangeChanged.connect(lambda *_: self._reflow())

    def minimumSizeHint(self) -> QSize:
        # un carrousel horizontal ne doit pas remonter une largeur min énorme au scroll area parent
        return QSize(1, 1)

    # --- façade QListWidget-like -------------------------------------------

    def addItem(self, item: QListWidgetItem):
        proxy = _CardItemProxy(item, None)
        card = Card(self, proxy)
        proxy._card = card
        if isinstance(item, CardItem):
            item._card = card  # setIcon sur l'item brut rafraîchit la carte
        self._items.append(proxy)
        self._cards.append(card)
        self._lay.addWidget(card, 0, len(self._items) - 1)
        self._reflow()

    def item(self, i: int):
        return self._items[i] if 0 <= i < len(self._items) else None

    def count(self) -> int:
        return len(self._items)

    def clear(self):
        self._hover_item = None
        self._current = -1
        for proxy in self._items:
            raw = proxy._item
            if isinstance(raw, CardItem):
                raw._card = None  # l'item ne doit plus rafraîchir une carte détruite
        for card in self._cards:
            self._lay.removeWidget(card)
            card.deleteLater()
        self._items.clear()
        self._cards.clear()
        self._inner.setFixedSize(0, 0)

    def currentItem(self):
        return self._items[self._current] if 0 <= self._current < len(self._items) else None

    def setCurrentRow(self, row: int):
        self._current = row
        if 0 <= row < len(self._cards):
            self._cards[row].setFocus()

    def move_focus(self, item, key: int) -> bool:
        """Flèches : gauche/droite ±1, haut/bas ±nb colonnes. Retourne True si géré."""
        if item not in self._items or not self._cards:
            return False
        columns = max(1, self._columns)
        deltas = {
            Qt.Key.Key_Left: -1,
            Qt.Key.Key_Right: 1,
            Qt.Key.Key_Up: -columns,
            Qt.Key.Key_Down: columns,
        }
        delta = deltas.get(key)
        if delta is None:
            return False
        current = self._items.index(item)
        target = max(0, min(len(self._items) - 1, current + delta))
        self.setCurrentRow(target)
        self.ensureWidgetVisible(self._cards[target], 20, 20)
        return True

    def itemAt(self, pos):
        """pos en coordonnées viewport -> item, ou None."""
        p = pos + self._scroll_offset()
        for card, proxy in zip(self._cards, self._items):
            if card.geometry().contains(p):
                return proxy
        return None

    def visualItemRect(self, item) -> QRect:
        """Géométrie de la carte de l'item, en coordonnées viewport (compat tests)."""
        off = self._scroll_offset()
        for card, proxy in zip(self._cards, self._items):
            if proxy is item:
                g = card.geometry()
                return QRect(g.x() - off.x(), g.y() - off.y(), g.width(), g.height())
        return QRect()

    def _scroll_offset(self):
        from PySide6.QtCore import QPoint
        return QPoint(self.horizontalScrollBar().value(), self.verticalScrollBar().value())

    def iconSize(self) -> QSize:
        return self._icon_size

    def setIconSize(self, size: QSize):
        self._icon_size = size

    def spacing(self) -> int:
        return self._spacing

    def setSpacing(self, s: int):
        self._spacing = s
        self._lay.setHorizontalSpacing(s)
        self._lay.setVerticalSpacing(s)

    def flow(self):
        return self._flow

    def setFlow(self, flow):
        self._flow = flow

    def isWrapping(self) -> bool:
        return self._wrapping

    def setWrapping(self, on: bool):
        self._wrapping = on

    def setViewMode(self, mode):
        pass  # toujours IconMode

    def setResizeMode(self, mode):
        pass

    def setDragDropMode(self, mode):
        self._dd_mode = mode

    def dragDropMode(self):
        return self._dd_mode

    def setWordWrap(self, on: bool):
        pass

    def card_size(self) -> QSize:
        return self._card_size

    def set_card_icon_fn(self, fn):
        """fn(item, hover) recompose l'icône de la carte (item.setIcon -> rafraîchi)."""
        self._card_icon_fn = fn

    def render_card(self, item, hover: bool = False):
        """Recompose l'icône d'un item via la fn enregistrée (les sites peuvent aussi\r
        appeler leur propre _card_icon : le proxy rafraîchit la carte au setIcon)."""
        if self._card_icon_fn is not None:
            self._card_icon_fn(item, hover)

    # --- modes grille / carrousel -------------------------------------------

    def set_grid_mode(self, on: bool):
        """True = grille pleine largeur (cards dynamiques) ; False = carrousel 1 ligne."""
        if self._grid_mode == on:
            return
        self._grid_mode = on
        self._wrapping = on
        self._flow = QListView.Flow.LeftToRight
        if on:
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)  # la grille scrolle
        else:
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self._set_card_size(CARD_SIZE)
        self._reflow()

    # compat : l'ancien nom branche directement sur le mode grille
    def set_dynamic_cards(self, on: bool):
        self.set_grid_mode(on)

    # --- hover / activation ---------------------------------------------------

    def set_hover(self, item, hover: bool = True):
        if item is self._hover_item:
            return
        old = self._hover_item
        self._hover_item = item if hover else None
        if self._card_icon_fn is not None:
            if old is not None:
                self._card_icon_fn(old, False)
            if hover and item is not None:
                self._card_icon_fn(item, True)

    def _activate(self, item, activated: bool):
        self._current = self._items.index(item) if item in self._items else -1
        if activated:
            self.itemActivated.emit(item)
        else:
            self.clicked.emit(item)
            self.itemClicked.emit(item)

    def _card_context_menu(self, card: Card, pos):
        proxy = self._items[self._cards.index(card)]
        self._current = self._cards.index(card)
        g = card.geometry()
        off = self._scroll_offset()
        from PySide6.QtCore import QPoint
        vp_pos = QPoint(g.x() + pos.x() - off.x(), g.y() + pos.y() - off.y())
        self.customContextMenuRequested.emit(vp_pos)

    # --- layout ---------------------------------------------------------------

    def _set_card_size(self, size: QSize):
        if size == self._card_size:
            return
        self._card_size = size
        self._icon_size = size
        for card in self._cards:
            card.resize_card(size)
        self.card_size_changed.emit(size)

    def inner_widget(self) -> QWidget:
        return self._inner

    def _available_width(self) -> int:
        """Largeur utile = viewport (la scrollbar verticale, quand visible, est déjà\r
        exclue du viewport). Placement explicite -> pas de réserve nécessaire, et comme\r
        cols ne peut que diminuer quand la scrollbar apparaît, le reflow converge."""
        return max(1, self.viewport().width())

    def available_width(self) -> int:
        """Largeur utile courante (API publique : SkeletonGrid s'aligne dessus)."""
        return self._available_width()

    def grid_columns(self) -> int:
        """Nombre de colonnes courant (API publique : SkeletonGrid s'aligne dessus)."""
        return self._columns

    def refresh_layout(self) -> None:
        """API publique : recalcule colonnes/cartes après un changement d'items."""
        self._reflow()

    def _reflow(self):
        if not self._items:
            return
        avail = self._available_width()
        if self._grid_mode:
            cols, card_w = grid_metrics(avail)
            size = QSize(card_w, card_height(card_w))
        else:
            cols = len(self._items)
            size = CARD_SIZE
        self._columns = cols
        self._set_card_size(size)
        # placement explicite : (row, col) — aucune règle de wrap impliquée
        for i, card in enumerate(self._cards):
            row, col = (i // cols, i % cols) if self._grid_mode else (0, i)
            self._lay.removeWidget(card)
            self._lay.addWidget(card, row, col)
        total_w = cols * size.width() + (cols - 1) * GAP
        rows = -(-len(self._items) // cols) if self._grid_mode else 1
        total_h = rows * size.height() + (rows - 1) * GAP
        self._inner.setFixedSize(total_w, total_h)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reflow()
        # ceinture : un resize manqué (widget caché puis affiché) est rattrapé au show
        QTimer.singleShot(0, self._reflow)

    def showEvent(self, event):
        super().showEvent(event)
        self._reflow()
        QTimer.singleShot(120, self._reflow)
