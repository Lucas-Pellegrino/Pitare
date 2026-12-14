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


def _eff_viewport_w(grid):
    """Largeur effective du viewport (même règle que CarouselList._effective_width)."""
    from PySide6.QtCore import Qt
    w = grid.viewport().width()
    sb = grid.verticalScrollBar()
    if grid.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded and not sb.isVisible():
        w -= sb.sizeHint().width()
    return max(1, w)


def _expected_card(w, sp=16):
    from PySide6.QtCore import QSize
    from pitare.ui.carousel import CELL_PAD
    # avec gridSize = card + CELL_PAD, le wrap est n*cell < largeur effective (mesuré)
    w = max(1, w - 1)  # wrap strict
    cols = max(1, w // (200 + CELL_PAD))
    cols = max(cols, -(-w // (300 + CELL_PAD)))
    cw = max(200, min(300, w // cols - CELL_PAD))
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
        exp = _expected_card(_eff_viewport_w(grid))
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

    from pitare.ui.carousel import CELL_PAD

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
    QTest.qWait(120)
    app.processEvents()
    QTest.qWait(60)
    vp = grid.viewport().width()
    size = grid.card_size()
    y0 = grid.visualItemRect(grid.item(0)).y()
    row0 = [grid.visualItemRect(grid.item(i)) for i in range(grid.count())
            if grid.visualItemRect(grid.item(i)).y() == y0]
    right = max(r.x() + r.width() for r in row0)
    gap = vp - right
    # invariant robuste : le gap résiduel ne dépasse pas une cellule + spacing
    # (la régression 2026-12-13 laissait ~300 px ; le remplissage exact vise ~10 px)
    assert gap <= size.width() + CELL_PAD + grid.spacing() + 2, f"gap trop grand: {gap} (card={size.width()}, vp={vp}, cols={len(row0)})"
    # marge visuelle de chaque côté = CELL_PAD/2 (icône centrée dans la cellule)
    assert row0[0].x() <= (size.width() + CELL_PAD) // 2 + 2, f"marge gauche trop grande: {row0[0].x()}"
    grid.close()


def test_dynamic_cards_refit_on_show_after_hidden_resize(app):
    """Régression 2026-12-13 : un onglet caché (page détail) ne reçoit pas resizeEvent ;
    au retour (showEvent), la taille des cards est recalculée et les lignes sont pleines."""
    from PySide6.QtCore import QSize
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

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
    stack = QStackedWidget()
    stack.addWidget(grid)
    stack.addWidget(QWidget())  # "page détail"
    host = QWidget()
    lay = QVBoxLayout(host)
    lay.addWidget(stack)
    host.resize(1400, 800)
    host.show()
    QTest.qWait(80)
    app.processEvents()
    size_1400 = grid.card_size()
    assert size_1400.width() > 200
    stack.setCurrentWidget(stack.widget(1))  # on va sur la fiche : grille cachée
    QTest.qWait(50)
    host.resize(1800, 900)  # resize pendant que la grille est cachée
    QTest.qWait(100)
    stack.setCurrentWidget(grid)  # retour sur le listing
    QTest.qWait(120)
    app.processEvents()
    vp = grid.viewport().width()
    assert grid.card_size() == _expected_card(_eff_viewport_w(grid)), (grid.card_size(), vp)
    assert grid.card_size() != size_1400  # le refit a suivi le resize caché
    y0 = grid.visualItemRect(grid.item(0)).y()
    row0 = [grid.visualItemRect(grid.item(i)) for i in range(grid.count())
            if grid.visualItemRect(grid.item(i)).y() == y0]
    right = max(r.x() + r.width() for r in row0)
    from pitare.ui.carousel import CELL_PAD as _CP
    assert vp - right <= grid.card_size().width() + _CP + grid.spacing() + 2, f"ligne incomplète après retour de fiche: gap={vp - right}"
    host.close()

def test_dynamic_cards_no_lost_column_when_scrollbar_hidden(app):
    """Régression 2026-12-13 : avec la scrollbar verticale cachée (peu de lignes),
    QListView wrappe selon viewport - largeur scrollbar ; si on ne réserve pas cette
    largeur, on perd une colonne entière (gap ~1 cellule à droite, ex. 235 px à 2560)."""
    from PySide6.QtCore import QSize
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    from pitare.ui.carousel import CELL_PAD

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
    host = QWidget()
    lay = QVBoxLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(grid)
    host.show()
    QTest.qWait(80)
    for w, h in ((2242, 1400), (1920, 1200), (1588, 1200), (1200, 1200), (900, 1200)):
        host.resize(w, h)
        QTest.qWait(60)
        app.processEvents()
        QTest.qWait(60)
        app.processEvents()
        vp = grid.viewport().width()
        eff = _eff_viewport_w(grid)
        size = grid.card_size()
        cell = size.width() + CELL_PAD
        y0 = grid.visualItemRect(grid.item(0)).y()
        row0 = [grid.visualItemRect(grid.item(i)) for i in range(grid.count())
                if grid.visualItemRect(grid.item(i)).y() == y0]
        cols = len(row0)
        expected_cols = max(1, (eff - 1) // cell)
        assert cols == expected_cols, f"w={w} vp={vp} eff={eff} cell={cell}: cols={cols} != {expected_cols}"
        right = max(r.x() + r.width() for r in row0)
        gap = vp - right
        assert gap < cell, f"w={w}: gap résiduel {gap} >= une cellule {cell} (colonne perdue)"
        assert row0[0].x() <= cell // 2 + 2, f"marge gauche trop grande: {row0[0].x()}"
    host.close()
