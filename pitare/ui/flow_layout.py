"""FlowLayout : QLayout qui fait passer les widgets à la ligne quand la
largeur manque (exemple classique Qt). Utilisé pour les barres de filtres :
un QHBoxLayout force sinon une largeur minimale égale à la somme de tous
les filtres, ce qui remonte jusqu'à la fenêtre (contenu qui déborde)."""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QSizePolicy, QWidget, QSpacerItem


class _FlexSpacer(QLayoutItem):
    """Espace horizontal flexible : absorbe le reste de la ligne courante."""

    def sizeHint(self) -> QSize:
        return QSize(0, 0)

    def minimumSize(self) -> QSize:
        return QSize(0, 0)

    def maximumSize(self) -> QSize:
        return QSize(16777215, 0)

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation.Horizontal

    def setGeometry(self, rect: QRect) -> None:
        pass

    def geometry(self) -> QRect:
        return QRect()

    def isEmpty(self) -> bool:
        return False


class FlowLayout(QLayout):
    def __init__(self, parent=None, margin: int = -1, h_spacing: int = -1, v_spacing: int = -1) -> None:
        super().__init__(parent)
        self._h_spacing = h_spacing
        self._v_spacing = v_spacing
        self._items: list[QLayoutItem] = []
        if margin >= 0:
            self.setContentsMargins(margin, margin, margin, margin)

    def __del__(self) -> None:
        while self.count():
            self.takeAt(0)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def addStretch(self, stretch: int = 0) -> None:
        self.addItem(_FlexSpacer())

    def addSpacing(self, size: int) -> None:
        self.addItem(QSpacerItem(size, 0, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum))

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return QSize(size.width() + m.left() + m.right(), size.height() + m.top() + m.bottom())

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        effective = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_height = effective.x(), effective.y(), 0
        for index, item in enumerate(self._items):
            h_space = self._h_spacing if self._h_spacing >= 0 else self.spacing()
            v_space = self._v_spacing if self._v_spacing >= 0 else self.spacing()
            if isinstance(item, _FlexSpacer):
                # Le stretch n'absorbe que le SLACK de la ligne courante : il réserve
                # la place des items qui le suivent (ex. compteur + « Réessayer » après
                # le stretch d'une barre de filtres) pour qu'ils restent sur la même
                # ligne, ancrés à droite quand ils tiennent. En fin de layout (rien
                # après), il absorbe tout le reste de la ligne comme avant.
                reserve = 0
                for nxt in self._items[index + 1:]:
                    if isinstance(nxt, _FlexSpacer):
                        break
                    nw = nxt.widget()
                    if nw is not None and nw.isHidden():
                        continue  # widget caché : ne prend pas de place
                    reserve += nxt.sizeHint().width() + h_space
                remaining = max(0, effective.right() - x - reserve)
                if not test_only:
                    item.setGeometry(QRect(x, y, remaining, line_height))
                x += remaining + h_space
                continue
            next_x = x + item.sizeHint().width() + h_space
            if next_x - h_space > effective.right() and line_height > 0:
                x = effective.x()
                y += line_height + v_space
                next_x = x + item.sizeHint().width() + h_space
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(x, y, item.sizeHint().width(), item.sizeHint().height()))
            x = next_x
            line_height = max(line_height, item.sizeHint().height())
        return y + line_height - rect.y() + m.bottom()
