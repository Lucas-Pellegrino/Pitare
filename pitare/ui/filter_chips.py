"""Chips des filtres actifs : une ligne de petits boutons « label × » sous une
barre de filtres — un chip par filtre actif, clic = reset de ce filtre, plus un
bouton « Tout effacer » qui appelle chaque reset une fois.

Le widget est volontairement « bête » : il ne connaît aucun filtre, c'est l'onglet
qui calcule la liste (key, label, reset_fn) via set_chips(). Aucun chip -> widget
entièrement caché.

`filter_pair()` est le helper des barres de filtres (FlowLayout) : une paire
label+contrôle INDIVISIBLE qui wrappe comme un seul bloc (jamais de label orphelin
séparé de son contrôle en fin de ligne).
"""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from ..i18n import tr
from .flow_layout import FlowLayout


def qt_amp(text) -> str:
    """Échappe « & » -> « && » pour un texte destiné à un widget à mnémonique
    (QPushButton, QAction...) : Qt interprète « &x » comme raccourci Alt+x et
    masque le & à l'affichage (les genres TMDB fr contiennent « & », ex.
    « Action & Adventure » -> affiché « Action _Adventure »)."""
    return str(text).replace("&", "&&")


def filter_pair(label_text: str, widget: QWidget, tooltip: str = "") -> QWidget:
    """Paire label+contrôle INDIVISIBLE pour FlowLayout : wrappe comme un seul bloc.

    Le FlowLayout traite la paire comme un item unique : au wrap, label et contrôle
    passent ENSEMBLE à la ligne suivante (jamais « Tri : » orphelin en fin de ligne,
    sa combo sur la ligne d'après). objectName "filterPair", label "filterLabel".
    """
    box = QWidget()
    box.setObjectName("filterPair")
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(8)
    lab = QLabel(label_text)
    lab.setObjectName("filterLabel")
    h.addWidget(lab)
    h.addWidget(widget)
    if tooltip:
        lab.setToolTip(tooltip)
        widget.setToolTip(tooltip)
        box.setToolTip(tooltip)
    return box


class FilterChips(QWidget):
    """Ligne de chips pour les filtres actifs d'une barre de filtres.

    set_chips([(key, label, reset_fn), ...]) : un QPushButton « label × » par chip
    (objectName "chipSoft", property "chipKey", tooltip i18n) ; clic -> reset_fn(). Le bouton
    « Tout effacer » (objectName "secondary") n'est visible que s'il y a au moins
    un chip ; clic -> chaque reset_fn() appelé une fois, puis repli immédiat.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._chips: list[tuple[str, str, callable]] = []
        self._layout = FlowLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self._clear_btn = QPushButton(tr("filters.chips.clear"), self)
        self._clear_btn.setObjectName("secondary")
        self._clear_btn.clicked.connect(self._on_clear)
        self.setVisible(False)

    def count(self) -> int:
        """Nombre de chips actifs (pratique pour les tests)."""
        return len(self._chips)

    def set_chips(self, chips) -> None:
        """(Re)crée les boutons : un par chip ; « Tout effacer » si au moins un chip ;
        widget caché quand la liste est vide."""
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None and widget is not self._clear_btn:
                widget.setParent(None)
                widget.deleteLater()
        self._chips = [(key, label, fn) for key, label, fn in chips]
        for key, label, fn in self._chips:
            btn = QPushButton(qt_amp(f"{label} ×"), self)
            btn.setObjectName("chipSoft")
            btn.setProperty("chipKey", key)
            btn.setToolTip(tr("filters.chip.remove"))
            btn.clicked.connect(lambda _checked=False, f=fn: f())
            self._layout.addWidget(btn)
        if self._chips:
            if self._layout.indexOf(self._clear_btn) < 0:
                self._layout.addWidget(self._clear_btn)
            self._clear_btn.setVisible(True)
            self.setVisible(True)
        else:
            self._clear_btn.setVisible(False)
            self.setVisible(False)

    def _on_clear(self) -> None:
        """« Tout effacer » : chaque reset_fn une fois (snapshot : un reset peut
        re-rendre et donc recharger la liste des chips), puis repli immédiat."""
        for _key, _label, fn in list(self._chips):
            fn()
        self.set_chips([])
