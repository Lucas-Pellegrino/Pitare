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


def test_physical_to_logical_conversion_dpr():
    """WM_NCHITTEST envoie lParam en pixels PHYSIQUES ecran ; Qt6 (per-monitor DPI aware)
    travaille en pixels logiques (device-independent) : il faut diviser par le DPR."""
    from pitare.ui.titlebar import physical_to_logical

    assert physical_to_logical(1440, 900, 1.5) == (960, 600)
    assert physical_to_logical(102, 52, 2.0) == (51, 26)
    assert physical_to_logical(100, 50, 1.0) == (100, 50)
    assert physical_to_logical(100, 50, 0) == (100, 50)  # DPR invalide -> no-op


def test_nchit_test_boutons_cliquables_a_150pct():
    """Regression bug frameless HiDPI : a DPR 1.5, le lParam WM_NCHITTEST est en pixels
    physiques. Sans conversion, le bouton close tombait en HTRIGHT (resize) au lieu
    de HTCLIENT -> boutons min/max/close incliquables, bords de resize partout."""
    from pitare.ui.titlebar import physical_to_logical

    wl, hl = 960, 600  # fenetre en coordonnees logiques Qt
    title = QRect(0, 0, wl, 40)
    btns = [QRect(wl - 46 * 3, 0, 46, 40), QRect(wl - 46 * 2, 0, 46, 40), QRect(wl - 46, 0, 46, 40)]
    dpr = 1.5
    # centre du bouton close, exprime en pixels PHYSIQUES ecran (comme lParam)
    cx, cy = int((wl - 23) * dpr), int(16 * dpr)
    # AVEC conversion physique->logique (comportement voulu) : bouton cliquable
    lx, ly = physical_to_logical(cx, cy, dpr)
    assert hit_test(lx, ly, wl, hl, title, btns) == HTCLIENT
    # SANS conversion (le bug) : le meme point tombait en resize
    assert hit_test(cx, cy, wl, hl, title, btns) == HTRIGHT
    # la titlebar (40 px logiques = 60 px physiques) reste zone de drag sur toute sa hauteur
    lx, ly = physical_to_logical(int(480 * dpr), int(30 * dpr), dpr)
    assert hit_test(lx, ly, wl, hl, title, btns) == HTCAPTION
    # le bord droit ne commence qu'aux 6 derniers px logiques (9 px physiques a 150%)
    lx, ly = physical_to_logical(int((wl - 3) * dpr), int(300 * dpr), dpr)
    assert hit_test(lx, ly, wl, hl, title, btns) == HTRIGHT
    lx, ly = physical_to_logical(int((wl - 20) * dpr), int(300 * dpr), dpr)
    assert hit_test(lx, ly, wl, hl, title, btns) == HTCLIENT


@pytest.mark.skipif(not sys.platform.startswith("win"), reason="win32 seulement")
def test_native_event_repond_toujours_htclient(app):
    """Régression click-through Mica : WM_NCHITTEST doit TOUJOURS être répondu par nous,
    même HTCLIENT. Sinon DefWindowProc retombe sur le hit-test alpha des fenêtres
    WS_EX_LAYERED (fond Mica alpha=0) et les pixels transparents laissent passer la
    souris jusqu'aux fenêtres du dessous (clics « en dessous de la fenêtre »)."""
    import ctypes
    from ctypes import wintypes

    from PySide6.QtCore import QPoint

    from test_ui_tabs import _close_window, _make_main_window

    from pitare.ui.titlebar import HTCAPTION, HTCLIENT, WM_NCHITTEST

    window = _make_main_window()
    window.resize(1280, 720)
    window.show()
    QTest.qWait(80)
    window.layout().activate()
    QTest.qWait(30)

    def send_nchit(gx, gy):
        msg = wintypes.MSG()
        msg.hwnd = wintypes.HWND(int(window.winId()))
        msg.message = WM_NCHITTEST
        msg.lParam = ((gy & 0xFFFF) << 16) | (gx & 0xFFFF)
        return window.nativeEvent(b"windows_generic_MSG", ctypes.addressof(msg))

    # point client (DPR=1 en offscreen) -> (True, HTCLIENT), pas de retour à DefWindowProc
    g = window.mapToGlobal(QPoint(640, 400))
    assert send_nchit(g.x(), g.y()) == (True, HTCLIENT)
    # point titlebar -> (True, HTCAPTION) : drag natif
    g2 = window.mapToGlobal(QPoint(640, 20))
    assert send_nchit(g2.x(), g2.y()) == (True, HTCAPTION)
    _close_window(window)


def test_titlebar_logo_widget(app):
    """La titlebar affiche le logo vectoriel embarque (LogoWidget), recolorable."""
    from pitare.i18n import tr
    from pitare.ui.logo import LogoWidget

    win = QMainWindow()
    tb = TitleBar(win, tr)
    logo = tb.findChild(LogoWidget, "titleLogo")
    assert logo is not None                      # plus de QLabel("P")
    assert logo.pixmap() is not None and not logo.pixmap().isNull()
    tb.set_theme("dark", "#00AA00")              # signature etendue avec accent
    assert logo.accent() == "#00AA00"
    win.close()
    win.deleteLater()
