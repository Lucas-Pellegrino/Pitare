"""Section de résultats repliable : header cliquable (chevron + titre) + contenu.

Le header se réduit/déplie (chevron ou clic sur le titre). Les sections
"catalogue" (allow_grid=True) ont en plus un bouton pour basculer entre
le carrousel (une ligne horizontale scrollable, mode par défaut) et la
grille complète.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from ..i18n import tr
from . import icons as ui_icons
from .empty_state import ICON_COLOR


class SectionHeader(QWidget):
    """Header cliquable d'une section : chevron + titre (+ bouton grille si allow_grid)."""

    toggled = Signal(bool)  # True = déplié
    grid_toggled = Signal(bool)  # True = mode grille complète

    def __init__(self, title: str = "", allow_grid: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("sectionHeader")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        self.chevron = QToolButton(self)
        self.chevron.setObjectName("sectionChevron")
        self.chevron.setCheckable(True)
        self.chevron.setChecked(True)
        self.chevron.setAutoRaise(True)
        self.chevron.setCursor(Qt.CursorShape.PointingHandCursor)
        self._set_chevron_icon(True)
        self.chevron.setToolTip(tr("search.section.collapse"))
        self.chevron.toggled.connect(self._on_chevron)
        row.addWidget(self.chevron)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("sectionTitle")
        self.title_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.title_label.installEventFilter(self)
        row.addWidget(self.title_label)
        row.addStretch(1)

        self.grid_btn = QToolButton(self)
        self.grid_btn.setObjectName("sectionGridBtn")
        self.grid_btn.setCheckable(True)
        self.grid_btn.setAutoRaise(True)
        self.grid_btn.setIcon(ui_icons.icon("grid", 14, ICON_COLOR))
        self.grid_btn.setToolTip(tr("search.section.show_grid"))
        self.grid_btn.setVisible(allow_grid)
        self.grid_btn.toggled.connect(self._on_grid_btn)
        row.addWidget(self.grid_btn)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.title_label and event.type() == QEvent.Type.MouseButtonRelease:
            self.chevron.setChecked(not self.chevron.isChecked())
            return True
        return super().eventFilter(obj, event)

    def _set_chevron_icon(self, expanded: bool) -> None:
        self.chevron.setIcon(ui_icons.icon("chevron-down" if expanded else "chevron-right", 14, ICON_COLOR))

    def _on_chevron(self, expanded: bool) -> None:
        self._set_chevron_icon(expanded)
        self.chevron.setToolTip(tr("search.section.collapse") if expanded else tr("search.section.expand"))
        self.toggled.emit(expanded)

    def _on_grid_btn(self, grid: bool) -> None:
        self.grid_btn.setToolTip(tr("search.section.show_carousel") if grid else tr("search.section.show_grid"))
        self.grid_toggled.emit(grid)

    def set_title(self, title: str) -> None:
        self.title_label.setText(title)

    def set_expanded(self, expanded: bool) -> None:
        self.chevron.setChecked(expanded)  # émet toggled si l'état change

    def is_expanded(self) -> bool:
        return self.chevron.isChecked()

    def set_grid_mode(self, grid: bool) -> None:
        self.grid_btn.setChecked(grid)

    def is_grid_mode(self) -> bool:
        return self.grid_btn.isChecked()


class CollapsibleSection(QWidget):
    """Une section : header + body. set_collapsed(True) masque le body, garde le header."""

    collapsed_changed = Signal(bool)  # True = repliée (émis par set_collapsed ET set_collapsed_animated)

    def __init__(self, title: str = "", allow_grid: bool = False, parent=None) -> None:
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.header = SectionHeader(title, allow_grid=allow_grid, parent=self)
        v.addWidget(self.header)
        self.body = QWidget(self)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(6)
        v.addWidget(self.body)
        self._anim: QPropertyAnimation | None = None
        self.header.toggled.connect(lambda expanded: self.set_collapsed_animated(not expanded))

    def add_body(self, widget) -> None:
        self.body_layout.addWidget(widget)

    def add_body_layout(self, layout) -> None:
        self.body_layout.addLayout(layout)

    def _set_header_expanded_silent(self, expanded: bool) -> None:
        """Met à jour le chevron sans émettre toggled (évite la réentrance avec l'anim)."""
        self.header.chevron.blockSignals(True)
        if self.header.is_expanded() != expanded:
            self.header.set_expanded(expanded)
        self.header.chevron.blockSignals(False)

    def set_collapsed(self, collapsed: bool) -> None:
        """Collapse synchrone (tests, rendu initial)."""
        self.body.setVisible(not collapsed)
        self._set_header_expanded_silent(not collapsed)
        self.collapsed_changed.emit(collapsed)

    def set_collapsed_animated(self, collapsed: bool, duration: int = 200) -> None:
        """Collapse animé (200 ms OutCubic) : le header tourne tout de suite, le body se replie."""
        self._set_header_expanded_silent(not collapsed)
        self.collapsed_changed.emit(collapsed)
        if not self.isVisible() or self.body.sizeHint().height() <= 0:
            self.set_collapsed(collapsed)
            return
        if self._anim is not None and self._anim.state() == QPropertyAnimation.State.Running:
            self._anim.stop()
        target = 0 if collapsed else self.body.sizeHint().height()
        self.body.setMaximumHeight(self.body.sizeHint().height())
        self.body.setVisible(True)
        anim = QPropertyAnimation(self.body, b"maximumHeight", self)
        anim.setDuration(duration)
        anim.setStartValue(self.body.maximumHeight())
        anim.setEndValue(target)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda c=collapsed: self._finish_collapse(c))
        self._anim = anim
        anim.start()

    def _finish_collapse(self, collapsed: bool) -> None:
        if collapsed:
            self.body.hide()
        else:
            self.body.setMaximumHeight(16777215)  # QWIDGETSIZE_MAX
            self.body.show()

    def is_collapsed(self) -> bool:
        return not self.header.is_expanded()

    def set_grid_mode(self, grid: bool) -> None:
        self.header.set_grid_mode(grid)

    def is_grid_mode(self) -> bool:
        return self.header.is_grid_mode()
