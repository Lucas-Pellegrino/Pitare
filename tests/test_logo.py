"""Tests du logo vectoriel embarque et du Loader global (pitare/ui/logo.py) — offscreen."""

import os

import pytest
from PySide6.QtWidgets import QApplication

from pitare.ui.logo import LogoWidget, logo_pixmap, logo_svg, logo_svg_path


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def test_logo_svg_path_resout_mode_source():
    p = logo_svg_path()
    assert os.path.exists(p)
    assert p.replace("\\", "/").endswith("assets/logo/pitare-mark.svg")


def test_logo_svg_injecte_accent_et_accent_light():
    svg = logo_svg("#12AB34")
    assert 'stop-color="#12AB34"' in svg                   # stop primaire remplace
    assert "#8B5CF6" not in svg and "#38BDF8" not in svg     # plus de couleurs fixes du degrade
    svg2 = logo_svg("#12AB34", "#AABBCC")
    assert 'stop-color="#AABBCC"' in svg2                   # accent_light explicite


def test_logo_pixmap_taille_dpr_non_null(app):
    pm = logo_pixmap(24, "#4F46E5", dpr=2.0)
    assert not pm.isNull()
    assert (pm.width(), pm.height()) == (48, 48)
    assert pm.devicePixelRatio() == 2.0


def test_logo_widget_affiche_et_recolore(app):
    w = LogoWidget(size=20, accent="#4F46E5")
    assert w.accent() == "#4F46E5"
    assert w.pixmap() is not None and not w.pixmap().isNull()
    w.set_accent("#00AA00")
    assert w.accent() == "#00AA00"


def test_loader_offscreen_arc_statique_sans_timer(app):
    from pitare.ui.logo import Loader
    ld = Loader(36, "#4F46E5")
    ld.show()
    assert not ld._timer.isActive()   # offscreen -> animations_enabled() False -> pas de timer
    ld.repaint()                       # paintEvent (arc statique) ne plante pas
    ld.hide()


def test_loader_set_color(app):
    from pitare.ui.logo import Loader
    ld = Loader(36, "#4F46E5")
    ld.set_color("#00AA00")
    assert ld.color() == "#00AA00"


def test_loader_signature_dropin_avec_parent(app):
    """Regression : Loader(36, color, parent) — le 3e positionnel est le parent
    (compat Spinner) ; thickness reste un kwarg."""
    from PySide6.QtWidgets import QWidget
    from pitare.ui.logo import Loader
    parent = QWidget()
    ld = Loader(36, "#4F46E5", parent)
    assert ld.parent() is parent
    assert ld._thickness == 3.0
    ld.show()
    ld.repaint()  # paintEvent avec parent OK
    parent.deleteLater()


def test_spinner_module_supprime():
    import importlib
    with pytest.raises(ImportError):
        importlib.import_module("pitare.ui.spinner")


def test_apply_settings_propage_accent_au_logo_et_au_loader(app, monkeypatch):
    from test_ui_tabs import _close_window, _make_main_window
    from pitare.ui.tokens import tokens
    monkeypatch.setattr("pitare.ui.main_window.save_settings", lambda *a, **k: None)
    window = _make_main_window()
    window.settings.accent_color = "#00AA00"
    window._apply_settings()
    assert window.titlebar.logo.accent() == "#00AA00"
    assert window.busy_spinner.color() == tokens("dark", "#00AA00")["accent_text"]
    _close_window(window)


def test_spec_embarque_les_svg_du_logo():
    with open("pitare.spec", encoding="utf-8") as f:
        spec = f.read()
    assert "assets/logo/pitare-mark.svg" in spec
