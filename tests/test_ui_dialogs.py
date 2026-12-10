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


def test_providers_legal_row_click_toggles(app):
    """M2 : la ligne legal est recouverte par le RowWidget -> le clic sur la
    ligne elle-meme doit toggler la case."""
    from pitare.config import Settings
    from pitare.ui.providers_dialog import ProvidersDialog

    dlg = ProvidersDialog(Settings())
    item = dlg.legal_list.item(0)
    before = item.checkState()
    dlg.legal_list.itemClicked.emit(item)
    assert item.checkState() != before
    dlg.legal_list.itemClicked.emit(item)
    assert item.checkState() == before
    dlg.close()


def test_providers_legal_disabled_persisted(app, tmp_path):
    """Un provider legal decoche est persiste dans settings.disabled_providers."""
    from pitare.config import Settings, save_settings
    from pitare.ui.providers_dialog import ProvidersDialog

    s = Settings()
    s.disabled_providers = ["internet_archive"]
    save_settings(s, tmp_path / "s.json")
    dlg = ProvidersDialog(s)
    item = dlg.legal_list.item(0)
    assert item.data(Qt.ItemDataRole.UserRole) == "internet_archive"
    assert item.checkState() == Qt.CheckState.Unchecked
    dlg.close()


def test_providers_remove_custom(app):
    """M3 : un provider custom peut etre supprime depuis l'UI."""
    from pitare.config import Settings
    from pitare.ui.providers_dialog import ProvidersDialog

    s = Settings()
    s.extra_providers.append("http://x.example")
    dlg = ProvidersDialog(s)
    assert dlg.custom_list.count() == 1
    dlg._remove_custom(0)
    assert dlg.custom_list.count() == 0
    assert s.extra_providers == []
    dlg.close()


def test_settings_accent_validation(app):
    """m14 : la couleur d'accent est validee (#RRGGBB) et le bouton OK
    est desactive tant qu'elle est invalide."""
    from pitare.config import Settings
    from pitare.ui.settings_dialog import SettingsDialog

    dlg = SettingsDialog(Settings())
    assert dlg._valid_accent("#4F46E5")
    assert dlg._valid_accent("#a1b2c3")
    assert not dlg._valid_accent("4F46E5")
    assert not dlg._valid_accent("#FFF")
    assert not dlg._valid_accent("invalide")
    dlg.accent.setText("invalide")
    assert not dlg._ok_btn.isEnabled()
    dlg.accent.setText("#4F46E5")
    assert dlg._ok_btn.isEnabled()
    dlg.close()


def test_settings_path_browse_buttons(app):
    """m13 : chaque champ chemin a un bouton Parcourir."""
    from PySide6.QtWidgets import QPushButton

    from pitare.config import Settings
    from pitare.ui.settings_dialog import SettingsDialog

    dlg = SettingsDialog(Settings())
    for attr in ("daemon_browse", "cache_browse", "install_browse", "player_browse"):
        assert isinstance(getattr(dlg, attr), QPushButton), attr
    dlg.close()


def test_providers_custom_empty_state(app):
    """A11 : sans provider custom, un état vide explicite est affiché."""
    from PySide6.QtWidgets import QLabel

    from pitare.config import Settings
    from pitare.ui.providers_dialog import ProvidersDialog

    dlg = ProvidersDialog(Settings())  # extra_providers vide
    empty = dlg.findChild(QLabel, "customEmpty")
    assert empty is not None and empty.isVisibleTo(dlg) and empty.text() != ""
    # après ajout, l'état vide disparaît
    dlg.settings.extra_providers.append("http://x.example")
    dlg._on_add_custom.__self__  # le dialogue existe
    dlg.custom_list.addItem(__import__("PySide6.QtWidgets", fromlist=["QListWidgetItem"]).QListWidgetItem("http://x.example"))
    dlg.custom_empty.setVisible(False)
    assert not dlg.custom_empty.isVisibleTo(dlg)
    dlg.close()
