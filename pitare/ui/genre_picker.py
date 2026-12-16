"""Sélecteur de genres multi-sélection : segmented 2 boutons (mode ET/OU ou Inclure/Exclure)
+ chips toggle (QPushButton#chipSoft, style existant testé WCAG AA) dans un FlowLayout.

Remplace les QListWidget à checkboxes (anime_tab.genre_list, catalogue.adv_genre_list) :
sélection visible en permanence, clic direct, clavier OK (checkable).
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..i18n import tr
from .filter_chips import filter_pair, qt_amp
from .flow_layout import FlowLayout


class GenrePicker(QWidget):
    """Genres cochables en chips + mode (segmented).

    - modes : [(clé i18n, valeur), ...] — 2 modes, ex. catalogue
      [("catalog.adv.mode.or", "|"), ("catalog.adv.mode.and", ",")] ou anime
      [("anime.filter.genre.mode.include", "in"), ("anime.filter.genre.mode.exclude", "not")]
    - set_genres([(label, value), ...]) repeuple les chips SANS émettre changed.
    - checked() -> values cochées ; checked_items() -> [(label, value), ...]
    - mode() -> valeur du mode courant ; set_mode(value) programmatique (sans signal).
    - changed émis sur toggle de chip ou de bouton de mode (interaction utilisateur).
    """

    changed = Signal()

    def __init__(self, label_key: str, modes: list[tuple[str, str]], parent=None) -> None:
        super().__init__(parent)
        self._modes = list(modes)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        seg = QWidget(self)
        seg.setObjectName("segControl")
        sh = QHBoxLayout(seg)
        sh.setContentsMargins(2, 2, 2, 2)
        sh.setSpacing(0)
        self._seg_group = QButtonGroup(self)
        self._seg_group.setExclusive(True)
        self._seg_btns: list[tuple[QPushButton, str]] = []
        for key, val in self._modes:
            b = QPushButton(tr(key), seg)
            b.setObjectName("segBtn")
            b.setCheckable(True)
            b.setProperty("modeValue", val)
            b.toggled.connect(self._on_mode_toggled)
            self._seg_group.addButton(b)
            sh.addWidget(b)
            self._seg_btns.append((b, val))
        if self._seg_btns:
            self._seg_btns[0][0].setChecked(True)
        lay.addWidget(filter_pair(tr(label_key) + " :", seg))

        self._chips_box = QWidget(self)
        self._chips_layout = FlowLayout(self._chips_box)
        self._chips_layout.setContentsMargins(0, 0, 0, 0)
        self._chips_layout.setSpacing(6)
        self._chips: list[tuple[QPushButton, object, str]] = []
        lay.addWidget(self._chips_box)

    def set_genres(self, items: list[tuple[str, object]]) -> None:
        """Repeuple les chips (label, value) sans émettre changed.

        Le label brut est conservé tel quel (valeur de filtre côté API) ; seul le
        texte du bouton est échappé (& -> &&) pour que Qt n'interprète pas le &
        comme un mnémonique (les genres TMDB fr contiennent « & »)."""
        for b, _v, _l in self._chips:
            b.setParent(None)
            b.deleteLater()
        self._chips = []
        for label, value in items:
            chip = QPushButton(qt_amp(label), self._chips_box)
            chip.setObjectName("chipSoft")
            chip.setCheckable(True)
            chip.setProperty("genreValue", value)
            chip.toggled.connect(self._on_chip_toggled)
            self._chips_layout.addWidget(chip)
            self._chips.append((chip, value, str(label)))

    def genres(self) -> list:
        """Tous les genres actuellement affichés : [(label brut, value), ...]."""
        return [(lbl, v) for _b, v, lbl in self._chips]

    def checked(self) -> list:
        return [v for b, v, _l in self._chips if b.isChecked()]

    def checked_items(self) -> list:
        return [(lbl, v) for b, v, lbl in self._chips if b.isChecked()]

    def set_checked(self, values: list) -> None:
        values = list(values)
        for b, v, _l in self._chips:
            b.blockSignals(True)
            b.setChecked(v in values)
            b.blockSignals(False)

    def mode(self) -> str:
        for b, v in self._seg_btns:
            if b.isChecked():
                return v
        return self._modes[0][1] if self._modes else ""

    def set_mode(self, value: str) -> None:
        for b, v in self._seg_btns:
            if v == value:
                b.blockSignals(True)
                b.setChecked(True)
                b.blockSignals(False)
                return

    def _on_chip_toggled(self, _checked: bool) -> None:
        self.changed.emit()

    def _on_mode_toggled(self, checked: bool) -> None:
        if checked:
            self.changed.emit()
