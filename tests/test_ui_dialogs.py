"""Tests offscreen : accessibilite du contenu quand la fenetre est trop petite
(sidebar scrollable, dialogue parametres avec boutons toujours visibles)."""


import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QScrollArea


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def test_sidebar_no_scrollbar_when_everything_fits(app):
    from pitare.i18n import tr
    from pitare.ui.sidebar import NavSidebar

    sb = NavSidebar(tr, "dark")
    sb.resize(224, 500)
    sb.show()
    QTest.qWait(20)
    assert sb.list.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    assert sb.list.verticalScrollBar().maximum() == 0  # tout tient : pas de scrollbar
    # les 6 entrees sont entierement dans la zone visible (pas de coupe en bas)
    vp_h = sb.list.viewport().height()
    for i in range(sb.list.count()):
        rect = sb.list.visualItemRect(sb.list.item(i))
        assert rect.bottom() <= vp_h, f"entree {i} coupee en bas de la sidebar"
    sb.close()


def test_sidebar_scrollbar_appears_when_window_too_short(app):
    from pitare.i18n import tr
    from pitare.ui.sidebar import NavSidebar

    sb = NavSidebar(tr, "dark")
    sb.resize(224, 240)  # trop court pour les 6 entrees + header + footer
    sb.show()
    QTest.qWait(20)
    assert sb.list.verticalScrollBar().maximum() > 0  # la scrollbar apparait
    sb.close()


def test_settings_dialog_scrollable_with_buttons_reachable(app):
    from pitare.config import load_settings
    from pitare.ui.settings_dialog import SettingsDialog

    dlg = SettingsDialog(load_settings())
    dlg.resize(560, 360)  # plus petit que le contenu complet
    dlg.show()
    QTest.qWait(20)
    scroll = dlg.findChild(QScrollArea, "settingsScroll")
    assert scroll is not None, "le contenu des parametres doit etre dans un QScrollArea"
    assert scroll.widget().height() > scroll.viewport().height()  # contenu scrollable
    btns = dlg.findChild(QDialogButtonBox)
    assert btns is not None
    # les boutons OK/Annuler restent dans la zone visible du dialogue (hors scroll)
    assert 0 <= btns.y() and btns.y() + btns.height() <= dlg.height()
    dlg.close()
