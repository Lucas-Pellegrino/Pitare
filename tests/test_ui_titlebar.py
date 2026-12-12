"""Tests de la titlebar custom (fenêtre frameless Win11) : hit-test pur + widget + intégration."""

import os
import sys

import pytest
from PySide6.QtCore import QRect
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMainWindow

from pitare.ui.titlebar import (
    HTBOTTOM,
    HTBOTTOMLEFT,
    HTBOTTOMRIGHT,
    HTCAPTION,
    HTCLIENT,
    HTLEFT,
    HTRIGHT,
    HTTOP,
    HTTOPLEFT,
    HTTOPRIGHT,
    TitleBar,
    hit_test,
)


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


W, H = 1280, 720
TITLE = QRect(0, 0, W, 40)
BTNS = [QRect(W - 46 * 3, 0, 46, 40), QRect(W - 46 * 2, 0, 46, 40), QRect(W - 46, 0, 46, 40)]


def test_hit_test_bords_et_coins():
    assert hit_test(2, 2, W, H, TITLE, BTNS) == HTTOPLEFT
    assert hit_test(W - 2, 2, W, H, TITLE, BTNS) == HTTOPRIGHT
    assert hit_test(2, H - 2, W, H, TITLE, BTNS) == HTBOTTOMLEFT
    assert hit_test(W - 2, H - 2, W, H, TITLE, BTNS) == HTBOTTOMRIGHT
    assert hit_test(2, 400, W, H, TITLE, BTNS) == HTLEFT
    assert hit_test(W - 2, 400, W, H, TITLE, BTNS) == HTRIGHT
    assert hit_test(400, 2, W, H, TITLE, BTNS) == HTTOP
    assert hit_test(400, H - 2, W, H, TITLE, BTNS) == HTBOTTOM


def test_hit_test_titre_drag_vs_boutons_vs_contenu():
    assert hit_test(400, 20, W, H, TITLE, BTNS) == HTCAPTION  # zone drag de la titlebar
    assert hit_test(W - 20, 20, W, H, TITLE, BTNS) == HTCLIENT  # bouton close
    assert hit_test(W - 46 - 20, 20, W, H, TITLE, BTNS) == HTCLIENT  # bouton max
    assert hit_test(W - 92 - 20, 20, W, H, TITLE, BTNS) == HTCLIENT  # bouton min
    assert hit_test(400, 400, W, H, TITLE, BTNS) == HTCLIENT  # contenu


def test_titlebar_widget_boutons(app):
    from pitare.i18n import tr

    win = QMainWindow()
    tb = TitleBar(win, tr)
    win.setCentralWidget(tb)
    win.resize(W, H)
    win.show()
    QTest.qWait(50)
    for b, name in ((tb.min_btn, "minBtn"), (tb.max_btn, "maxBtn"), (tb.close_btn, "closeBtn")):
        assert b.objectName() == name
        assert (b.width(), b.height()) == (46, 32)
        assert b.toolTip() != ""
    assert tb.height() == 40
    # max toggle : agrandit puis restaure
    assert not win.isMaximized()
    tb.max_btn.click()
    QTest.qWait(30)
    assert win.isMaximized()
    assert tb.max_btn.toolTip() != tr("titlebar.maximize")  # devenu « Restaurer »
    tb.max_btn.click()
    QTest.qWait(30)
    assert not win.isMaximized()
    win.close()
    win.deleteLater()


@pytest.mark.skipif(not sys.platform.startswith("win"), reason="frameless activé seulement sur win32")
def test_mainwindow_frameless_et_nchit_test(app):
    """Sur win32, MainWindow est frameless avec titlebar custom ; _nchit_test la pilote."""
    from test_ui_tabs import _close_window, _make_main_window

    from pitare.ui.titlebar import HTCAPTION, HTCLIENT, HTLEFT

    window = _make_main_window()
    assert window.titlebar is not None
    assert window._frameless
    window.resize(W, H)
    window.show()
    QTest.qWait(80)
    window.layout().activate()
    QTest.qWait(30)
    # centre de la titlebar -> HTCAPTION (drag), contenu -> HTCLIENT, bord gauche -> HTLEFT
    tb = window.titlebar
    cx = tb.width() // 2
    assert window._nchit_test(cx, 20) == HTCAPTION
    assert window._nchit_test(cx, 400) == HTCLIENT
    assert window._nchit_test(2, 400) == HTLEFT
    # le bouton close reste cliquable (HTCLIENT)
    cb = tb.close_btn
    pt = cb.mapTo(window, cb.rect().center())
    assert window._nchit_test(pt.x(), pt.y()) == HTCLIENT
    _close_window(window)


@pytest.mark.skipif(not sys.platform.startswith("win"), reason="win32 seulement")
def test_mica_desactive_en_offscreen(app):
    """En offscreen (captures/tests), le Mica reste OFF : pas de fond translucide."""
    from test_ui_tabs import _close_window, _make_main_window

    window = _make_main_window()
    assert window._frameless  # frameless actif sur win32 même offscreen
    assert window._mica is False  # mais pas le Mica en offscreen
    _close_window(window)
