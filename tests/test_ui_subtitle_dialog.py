"""Tests offscreen du dialogue de choix des sous-titres + setting ask_subtitle_language."""

import os

import pytest
from PySide6.QtWidgets import QApplication

from pitare.config import Settings
from pitare.ui.subtitle_dialog import SubtitleDialog


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def test_settings_default_asks_subtitle():
    assert Settings().ask_subtitle_language is True


def test_dialog_defaults_to_current_lang(app):
    dlg = SubtitleDialog("en")
    assert dlg.lang.currentData() == "en"
    lang, remember = dlg.selected()
    assert lang == "en"
    assert remember is False


def test_dialog_none_and_remember(app):
    dlg = SubtitleDialog("fr")
    idx = dlg.lang.findData("")
    assert idx >= 0
    dlg.lang.setCurrentIndex(idx)
    dlg.remember.setChecked(True)
    lang, remember = dlg.selected()
    assert lang == ""
    assert remember is True
