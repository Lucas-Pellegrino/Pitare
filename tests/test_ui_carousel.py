"""CarouselList : recomposition de l'icône au survol (hover) des cards."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QListWidget, QListWidgetItem  # noqa: E402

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


def _expected_card(w, sp=16):
    from PySide6.QtCore import QSize
    pad = 4  # sizeHint = card + QSize(4,4) ; wrap si sp + n*(sizeHint+sp) > viewport (mesuré)
    avail = max(1, w - 2 * sp - 1)
    cols = max(1, avail // (200 + pad + sp))
    cols = max(cols, -(-avail // (300 + pad + sp)))
    cw = max(200, min(300, avail // cols - pad - sp))
    return QSize(cw, round(cw * 267 / 200))


def test_dynamic_cards_fill_width(app):
    from pitare.ui.thumbnails import CARD_SIZE
    grid = CarouselList()
    grid.setSpacing(16)
    grid.set_dynamic_cards(True)
    grid.show()
    app.processEvents()
    for w in (500, 900, 1400, 2200):
        grid.resize(w, 600)
        app.processEvents()
        exp = _expected_card(grid.viewport().width())
        assert grid.card_size() == exp, (w, grid.viewport().width(), grid.card_size(), exp)
        assert grid.iconSize() == exp
        assert 200 <= exp.width() <= 300
    grid.close()


def test_dynamic_cards_signal_emitted_once_per_change(app):
    grid = CarouselList()
    grid.setSpacing(16)
    grid.set_dynamic_cards(True)
    grid.show()
    app.processEvents()
    seen = []
    grid.card_size_changed.connect(lambda s: seen.append(s))
    grid.resize(900, 600)
    app.processEvents()
    assert len(seen) == 1  # CARD_SIZE initial -> taille calculée : 1 emission
    grid.resize(900, 600)
    app.processEvents()
    assert len(seen) == 1  # même largeur -> aucune émission
    grid.resize(1400, 600)
    app.processEvents()
    assert len(seen) == 2 and seen[0] != seen[1]
    grid.close()


def test_dynamic_cards_off_keeps_card_size(app):
    from pitare.ui.thumbnails import CARD_SIZE
    grid = CarouselList()
    grid.setSpacing(16)
    grid.set_dynamic_cards(True)
    grid.show()
    app.processEvents()
    grid.resize(1400, 600)
    app.processEvents()
    assert grid.card_size().width() > 200
    grid.set_dynamic_cards(False)
    assert grid.card_size() == CARD_SIZE
    assert grid.iconSize() == CARD_SIZE
    grid.resize(500, 600)
    app.processEvents()
    assert grid.card_size() == CARD_SIZE
    grid.close()


def test_dynamic_cards_row_actually_fills_width(app):
    """Régression 2026-12-13 : le wrap QListView IconMode se fait selon le sizeHint
    (card + 4 px), pas iconSize — la ligne remplie ne doit pas laisser de grand gap."""
    from PySide6.QtCore import QSize
    from PySide6.QtTest import QTest

    grid = CarouselList()
    grid.setSpacing(16)
    grid.setViewMode(QListWidget.ViewMode.IconMode)
    grid.setFlow(QListWidget.Flow.LeftToRight)
    grid.setWrapping(True)
    grid.setResizeMode(QListWidget.ResizeMode.Adjust)
    grid.set_dynamic_cards(True)
    grid.card_size_changed.connect(
        lambda size: [grid.item(i).setSizeHint(size + QSize(4, 4)) for i in range(grid.count())])
    for i in range(24):
        item = QListWidgetItem()
        item.setSizeHint(grid.card_size() + QSize(4, 4))
        grid.addItem(item)
    grid.resize(1400, 800)
    grid.show()
    app.processEvents()
    QTest.qWait(80)
    app.processEvents()
    vp = grid.viewport().width()
    size = grid.card_size()
    y0 = grid.visualItemRect(grid.item(0)).y()
    row0 = [grid.visualItemRect(grid.item(i)) for i in range(grid.count())
            if grid.visualItemRect(grid.item(i)).y() == y0]
    right = max(r.x() + r.width() for r in row0)
    gap = vp - right
    assert gap <= size.width() + grid.spacing(), f"gap trop grand: {gap} (card={size.width()}, vp={vp})"
    # la ligne couvre au moins les 2/3 de la largeur
    assert right >= vp * 0.66, f"ligne trop courte: right={right} vp={vp}"
    grid.close()
