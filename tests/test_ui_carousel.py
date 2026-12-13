"""CarouselList : recomposition de l'icône au survol (hover) des cards."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QListWidgetItem  # noqa: E402

from pitare.ui.carousel import CarouselList  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_hover_recompose_et_restauration(app):
    grid = CarouselList()
    calls = []
    grid.set_card_icon_fn(lambda item, hover: calls.append((item.text(), hover)))
    a = QListWidgetItem("a")
    b = QListWidgetItem("b")
    grid.addItem(a)
    grid.addItem(b)
    grid.set_hover(b)
    assert calls == [("b", True)]
    grid.set_hover(a)  # restaure b, survole a
    assert calls == [("b", True), ("b", False), ("a", True)]
    grid.set_hover(a)  # même item -> aucun appel
    assert len(calls) == 3
    grid.set_hover(None)  # sortie de la grille -> restaure
    assert calls[-1] == ("a", False)
    assert grid._hover_item is None


def test_sans_fn_aucun_appel_ne_plante_pas(app):
    grid = CarouselList()
    a = QListWidgetItem("a")
    grid.addItem(a)
    grid.set_hover(a)  # pas de fn : juste mémorise
    assert grid._hover_item is a


def test_clear_oublie_le_hover_sans_rappeler_la_fn(app):
    grid = CarouselList()
    calls = []
    grid.set_card_icon_fn(lambda item, hover: calls.append((item.text(), hover)))
    a = QListWidgetItem("a")
    grid.addItem(a)
    grid.set_hover(a)
    grid.clear()  # l'item est détruit : la fn ne doit pas être rappelée dessus
    assert grid._hover_item is None
    assert calls == [("a", True)]
