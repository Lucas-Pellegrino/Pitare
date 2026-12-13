"""Tests offscreen : accessibilite de la sidebar quand la fenetre est trop petite
(scrollable, entrees entierement visibles quand tout tient)."""


import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication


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
    # les 7 entrees sont entierement dans la zone visible (pas de coupe en bas)
    vp_h = sb.list.viewport().height()
    for i in range(sb.list.count()):
        rect = sb.list.visualItemRect(sb.list.item(i))
        assert rect.bottom() <= vp_h, f"entree {i} coupee en bas de la sidebar"

    sb.close()


def test_sidebar_scrollbar_appears_when_window_too_short(app):
    from pitare.i18n import tr
    from pitare.ui.sidebar import NavSidebar

    sb = NavSidebar(tr, "dark")
    sb.resize(224, 150)  # trop court pour les 7 entrees (header reduit depuis la refonte sidebar)
    sb.show()
    QTest.qWait(20)
    assert sb.list.verticalScrollBar().maximum() > 0  # la scrollbar apparait
    sb.close()
