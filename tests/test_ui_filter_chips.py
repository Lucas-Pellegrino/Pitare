"""Tests offscreen du widget FilterChips (chips des filtres actifs + reset).

Le widget est « bête » : c'est l'onglet qui calcule la liste des chips ;
ici on teste le contrat du widget lui-même (visibilité, boutons, clics).
"""

import os

import pytest
from PySide6.QtWidgets import QApplication, QPushButton

from pitare.i18n import tr
from pitare.ui.filter_chips import FilterChips


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def _chip_buttons(w):
    return w.findChildren(QPushButton, "chipSoft")


def test_no_chips_widget_hidden(app):
    """set_chips([]) -> widget entièrement caché, aucun bouton chip."""
    w = FilterChips()
    w.show()
    w.set_chips([])
    assert w.isHidden() or not w.isVisible()
    assert w.count() == 0
    assert _chip_buttons(w) == []
    w.close()
    w.deleteLater()


def test_two_chips_visible_with_clear_button(app):
    """set_chips avec 2 chips -> widget visible, 2 boutons « label × » + « Tout effacer »."""
    w = FilterChips()
    w.show()
    w.set_chips([
        ("genre", "Genre : Action", lambda: None),
        ("rating", "Note min. : ≥ 8", lambda: None),
    ])
    assert w.count() == 2
    assert not w.isHidden()
    btns = _chip_buttons(w)
    assert len(btns) == 2
    assert btns[0].text() == "Genre : Action ×"
    assert btns[1].text() == "Note min. : ≥ 8 ×"
    assert btns[0].toolTip() == tr("filters.chip.remove")
    clear = w.findChild(QPushButton, "secondary")
    assert clear is not None
    assert clear.isVisibleTo(w)
    assert clear.text() == tr("filters.chips.clear")
    w.close()
    w.deleteLater()


def test_click_chip_calls_only_its_reset_fn(app):
    """Clic sur un chip -> son reset_fn est appelé (et pas les autres)."""
    calls = []
    w = FilterChips()
    w.set_chips([
        ("a", "Filtre A", lambda: calls.append("a")),
        ("b", "Filtre B", lambda: calls.append("b")),
    ])
    _chip_buttons(w)[0].click()
    assert calls == ["a"]
    _chip_buttons(w)[1].click()
    assert calls == ["a", "b"]
    w.deleteLater()


def test_clear_calls_every_reset_fn_once_and_hides(app):
    """« Tout effacer » -> chaque reset_fn appelé une fois, puis widget caché."""
    calls = []
    w = FilterChips()
    w.show()
    w.set_chips([
        ("a", "Filtre A", lambda: calls.append("a")),
        ("b", "Filtre B", lambda: calls.append("b")),
        ("c", "Filtre C", lambda: calls.append("c")),
    ])
    clear = w.findChild(QPushButton, "secondary")
    clear.click()
    assert sorted(calls) == ["a", "b", "c"]
    assert w.count() == 0
    assert w.isHidden() or not w.isVisible()
    assert _chip_buttons(w) == []
    w.close()
    w.deleteLater()


def test_ampersand_in_chip_label_escaped_for_mnemonic(app):
    """Un label contenant « & » (ex. un genre TMDB « Science-Fiction & Fantastique »)
    ne doit pas perdre son & : QPushButton interprète & comme mnémonique, le texte
    du bouton est échappé (&&) pour afficher le & littéral."""
    w = FilterChips()
    w.set_chips([("genre", "Genre : Science-Fiction & Fantastique", lambda: None)])
    btns = _chip_buttons(w)
    assert len(btns) == 1
    assert btns[0].text() == "Genre : Science-Fiction && Fantastique ×"
    w.deleteLater()


def test_set_chips_replaces_old_chips(app):
    """Un nouvel appel à set_chips remplace les anciens boutons (pas d'accumulation)."""
    w = FilterChips()
    w.set_chips([("a", "A", lambda: None), ("b", "B", lambda: None)])
    assert len(_chip_buttons(w)) == 2
    w.set_chips([("c", "C", lambda: None)])
    btns = _chip_buttons(w)
    assert len(btns) == 1
    assert btns[0].text() == "C ×"
    w.deleteLater()
