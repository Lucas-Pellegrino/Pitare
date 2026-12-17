"""CardGrid : grille de cards pleine largeur (QScrollArea + QGridLayout, placement explicite).

Deterministe : les colonnes sont calculées par CardGrid._reflow et placées une par une
(row, col) — aucun wrap implicite de QListView.
"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QListWidgetItem, QVBoxLayout, QWidget  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from pitare.ui.card_grid import GAP, CARD_MAX_W, CARD_MIN_W, CardGrid, CardItem, card_height  # noqa: E402
from pitare.ui.thumbnails import CARD_SIZE  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _make_grid(n=24, grid_mode=True):
    host = QWidget()
    lay = QVBoxLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)
    grid = CardGrid()
    grid.set_grid_mode(grid_mode)
    for i in range(n):
        item = QListWidgetItem(f"item {i}")
        grid.addItem(item)
    lay.addWidget(grid)
    return host, grid


def _rows(grid):
    """Regroupe les cards par ligne (y) à partir de visualItemRect."""
    rows = {}
    for i in range(grid.count()):
        r = grid.visualItemRect(grid.item(i))
        rows.setdefault(r.y(), []).append(r)
    return [sorted(v, key=lambda r: r.x()) for _k, v in sorted(rows.items())]


@pytest.mark.parametrize("avail,expected_cols", [(1280, 5), (1600, 6), (1920, 7), (700, 3), (300, 1)])
def test_grid_metrics_shared_column_count(avail, expected_cols):
    """grid_metrics() est le calcul unique partagé CardGrid/SkeletonGrid :
    colonnes = min(avail // (MIN+GAP), ceil(avail // (MAX+GAP))), card clampée."""
    from pitare.ui.card_grid import grid_metrics

    cols, card_w = grid_metrics(avail)
    assert cols == expected_cols
    assert CARD_MIN_W <= card_w <= CARD_MAX_W


def test_card_item_seticon_sur_item_brut_rafraichit_la_card(app):
    """Régression 2026-12-14 : les sites tiennent l'item BRUT et recomposent via
    item.setIcon (rendu initial, vignette arrivée, rethème, refit). Sans le lien
    CardItem._card, la QLabel Card restait grise au repos (pixmap mis à jour
    seulement au hover via le proxy) — « cards grisées au changement de page »."""
    from PySide6.QtGui import QColor, QIcon, QPixmap

    host = QWidget()
    lay = QVBoxLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)
    grid = CardGrid()
    grid.set_grid_mode(True)
    lay.addWidget(grid)
    host.resize(1200, 800)
    host.show()
    QTest.qWait(20)
    item = CardItem()
    grid.addItem(item)
    pix = QPixmap(grid.card_size())
    pix.fill(QColor(200, 30, 30))
    item.setIcon(QIcon(pix))  # appel sur l'item brut, comme dans anime_tab/catalogue/...
    card = grid._cards[0]
    assert card.pixmap() is not None and not card.pixmap().isNull(),         "setIcon sur l'item brut doit rafraîchir la carte visible"
    # clear() doit détacher la carte de l'item (plus de refresh sur item détruit)
    grid.clear()
    assert item._card is None


def test_hover_recompose_et_restauration(app):
    _host, grid = _make_grid(2)
    calls = []
    grid.set_card_icon_fn(lambda item, hover: calls.append((item.text(), hover)))
    a, b = grid.item(0), grid.item(1)
    grid.set_hover(b, True)
    assert calls == [("item 1", True)]
    grid.set_hover(a, True)
    assert calls == [("item 1", True), ("item 1", False), ("item 0", True)]
    grid.set_hover(a, True)  # même item -> aucun appel
    assert len(calls) == 3
    grid.set_hover(None, False)
    assert calls[-1] == ("item 0", False)


def test_clear_oublie_le_hover(app):
    _host, grid = _make_grid(1)
    calls = []
    grid.set_card_icon_fn(lambda item, hover: calls.append((item.text(), hover)))
    grid.set_hover(grid.item(0), True)
    grid.clear()
    assert grid.count() == 0
    assert calls == [("item 0", True)]  # pas de rappel sur item détruit


def test_grid_fills_width_exactly(app):
    """Le nb de colonnes est explicite : total = cols*card + (cols-1)*GAP <= viewport,
    et le gap résiduel < 1 card. Aucune colonne perdue."""
    host, grid = _make_grid(24, grid_mode=True)
    host.resize(1292, 900)
    host.show()
    QTest.qWait(150)
    for w in (700, 1000, 1292, 1600, 1920, 2560):
        host.resize(w, 1200)
        QTest.qWait(60)
        app.processEvents()
        vp = grid.viewport().width()
        card = grid.card_size()
        assert CARD_MIN_W <= card.width() <= CARD_MAX_W
        assert card.height() == card_height(card.width())
        rows = _rows(grid)
        assert rows, "aucune ligne"
        cols = len(rows[0])
        expected_cols = max(1, min(vp // (CARD_MIN_W + GAP), -(-vp // (CARD_MAX_W + GAP))))
        assert cols == expected_cols, f"w={w} vp={vp} card={card.width()}: cols={cols} != {expected_cols}"
        # remplissage : la ligne occupe toute la largeur à < 1 card près
        right = max(r.right() for r in rows[0])
        gap = vp - right
        assert 0 <= gap < card.width(), f"w={w}: gap résiduel {gap} >= card {card.width()}"
        # marge gauche nulle (la 1ere carte colle au bord du viewport)
        assert rows[0][0].x() <= 2, f"marge gauche {rows[0][0].x()}"
    host.close()


def test_grid_refit_on_show_after_hidden_resize(app):
    """Onglet caché (page détail) : pas de resizeEvent -> au showEvent, reflow."""
    from PySide6.QtWidgets import QStackedWidget

    grid = CardGrid()
    grid.set_grid_mode(True)
    for i in range(24):
        grid.addItem(QListWidgetItem(f"item {i}"))
    host = QWidget()
    stack = QStackedWidget()
    stack.addWidget(grid)
    stack.addWidget(QWidget())
    lay = QVBoxLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(stack)
    host.resize(1200, 900)
    host.show()
    QTest.qWait(120)
    assert grid.card_size().width() > CARD_MIN_W
    stack.setCurrentWidget(stack.widget(1))
    QTest.qWait(50)
    host.resize(1900, 1000)  # resize pendant que la grille est cachée
    QTest.qWait(120)
    stack.setCurrentWidget(grid)
    QTest.qWait(150)
    app.processEvents()
    vp = grid.viewport().width()
    rows = _rows(grid)
    cols = len(rows[0])
    expected_cols = max(1, min(vp // (CARD_MIN_W + GAP), -(-vp // (CARD_MAX_W + GAP))))
    assert cols == expected_cols, f"vp={vp}: cols={cols} != {expected_cols}"
    right = max(r.right() for r in rows[0])
    assert vp - right < grid.card_size().width()
    host.close()


def test_carousel_mode_single_row_fixed_size(app):
    host, grid = _make_grid(8, grid_mode=False)
    host.resize(1200, 400)
    host.show()
    QTest.qWait(120)
    assert grid.card_size() == CARD_SIZE
    rows = _rows(grid)
    assert len(rows) == 1  # une seule ligne horizontale
    assert len(rows[0]) == 8
    assert grid.isWrapping() is False
    host.close()


def test_grid_mode_toggle_back_to_carousel(app):
    host, grid = _make_grid(8, grid_mode=True)
    host.resize(1600, 900)
    host.show()
    QTest.qWait(120)
    assert grid.card_size().width() > CARD_MIN_W
    grid.set_grid_mode(False)
    QTest.qWait(60)
    assert grid.card_size() == CARD_SIZE
    assert len(_rows(grid)) == 1
    grid.set_grid_mode(True)
    QTest.qWait(60)
    assert grid.card_size().width() > CARD_MIN_W
    host.close()


def test_clicked_and_current_item(app):
    _host, grid = _make_grid(3)
    seen = []
    grid.clicked.connect(lambda item: seen.append(("clicked", item.text())))
    grid.itemActivated.connect(lambda item: seen.append(("activated", item.text())))
    grid._activate(grid.item(1), activated=False)
    grid._activate(grid.item(1), activated=True)
    assert seen == [("clicked", "item 1"), ("activated", "item 1")]
    assert grid.currentItem() is grid.item(1)
    grid.setCurrentRow(2)
    assert grid.currentItem() is grid.item(2)


def test_arrow_keys_move_card_focus_by_visual_row(app):
    """Flèches dans une grille de cards : gauche/droite ±1, haut/bas ±nb colonnes."""
    host, grid = _make_grid(12, grid_mode=True)
    host.resize(1000, 900)
    host.show()
    QTest.qWait(100)
    first_row_y = grid._cards[0].geometry().y()
    columns = sum(card.geometry().y() == first_row_y for card in grid._cards)
    assert columns >= 2
    grid.setCurrentRow(0)
    QTest.keyClick(grid._cards[0], Qt.Key.Key_Right)
    assert grid.currentItem() is grid.item(1)
    QTest.keyClick(grid._cards[1], Qt.Key.Key_Down)
    assert grid.currentItem() is grid.item(1 + columns)
    QTest.keyClick(grid._cards[1 + columns], Qt.Key.Key_Left)
    assert grid.currentItem() is grid.item(columns)
    QTest.keyClick(grid._cards[columns], Qt.Key.Key_Up)
    assert grid.currentItem() is grid.item(0)
    assert grid._cards[0].hasFocus()
    host.close()
