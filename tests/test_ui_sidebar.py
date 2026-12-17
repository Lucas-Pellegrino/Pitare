"""Refonte sidebar 2026-12-13 : identité unique (titlebar), recherche + daemon
hébergés dans la sidebar, nav en pilules, rail compact propre."""


import os

import pytest
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton, QApplication

from pitare.i18n import tr
from pitare.ui.sidebar import NavSidebar


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def _sidebar(**kw):
    sb = NavSidebar(tr, "dark", **kw)
    sb.resize(224, 600)
    sb.show()
    return sb


def test_no_brand_no_section_label_in_sidebar(app):
    sb = _sidebar()
    assert sb.findChild(QLabel, "logo") is None         # plus de doublon avec la titlebar
    assert sb.findChild(QLabel, "appName") is None
    assert sb.findChild(QLabel, "sectionLabel") is None  # label « NAVIGATION » supprimé
    sb.close()


def test_search_and_daemon_hosted_in_sidebar(app):
    search = QLineEdit()
    search.setObjectName("sideSearch")
    search.setPlaceholderText(tr("search.placeholder"))
    daemon = QPushButton("daemon vX · 1/2")
    daemon.setObjectName("daemonPill")
    sb = _sidebar(search_btn=search, daemon_btn=daemon)
    assert search.parent() is sb
    assert daemon.parent() is sb
    assert sb.search_btn is search
    assert sb.daemon_btn is daemon
    sb.close()


def test_rail_compacts_search_and_daemon(app):
    search = QLineEdit()
    search.setPlaceholderText(tr("search.placeholder"))
    daemon = QPushButton("")
    sb = _sidebar(search_btn=search, daemon_btn=daemon)
    sb.set_daemon_text("daemon v0.4.1 · 80/85")
    assert daemon.text() == "daemon v0.4.1 · 80/85"     # déplié : texte affiché
    assert search.isVisibleTo(sb) and not sb.search_icon_btn.isVisibleTo(sb)
    sb.set_collapsed(True)
    assert sb.width() == 64
    assert not search.isVisibleTo(sb)                   # rail : champ masqué
    assert sb.search_icon_btn.isVisibleTo(sb)           # rail : icône loupe seule
    assert daemon.text() == ""                          # rail : point coloré seul
    assert sb.collapse_btn.toolTip() == tr("sidebar.expand")
    sb.set_collapsed(False)
    assert search.isVisibleTo(sb)                       # retour déplié
    assert not sb.search_icon_btn.isVisibleTo(sb)
    assert daemon.text() == "daemon v0.4.1 · 80/85"

    sb.close()


def test_rail_search_icon_emits_signal(app):
    """Clic sur l'icône loupe en rail émet search_icon_clicked (-> palette)."""
    search = QLineEdit()
    sb = _sidebar(search_btn=search)
    sb.set_collapsed(True)
    got = []
    sb.search_icon_clicked.connect(lambda: got.append(True))
    sb.search_icon_btn.click()
    assert got == [True]
    sb.close()

def test_collapse_button_is_full_width_footer(app):
    sb = _sidebar()
    assert sb.collapse_btn.parent() is sb
    assert sb.collapse_btn.width() >= 180                # plein large (224 - 2x12 marges)
    sb.close()


def test_set_current_same_row_emits_section_changed(app):
    """set_current sur la ligne déjà active réémet section_changed (sinon la fiche
    détail ne se ferme pas quand on redemande la section courante)."""
    sb = _sidebar()
    rows = []
    sb.section_changed.connect(rows.append)
    sb.set_current(0)
    assert rows == [0]
    sb.list.setCurrentRow(1)
    rows.clear()
    sb.list.itemPressed.emit(sb.list.item(1))
    assert rows == [1]
    sb.close()
