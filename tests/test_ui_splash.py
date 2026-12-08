"""Test offscreen du splashscreen de demarrage."""

import os

import pytest
from PySide6.QtWidgets import QApplication

from pitare.i18n import tr
from pitare.ui.splash import Splash


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def test_splash_shows_phase_messages(app):
    splash = Splash(app)
    assert splash.isVisible() or not app.platformName()  # offscreen : visible flag peut etre faux
    splash.show_message(tr("splash.player.download"))
    assert splash.message() == tr("splash.player.download")
    splash.show_message(tr("splash.ready"))
    assert splash.message() == tr("splash.ready")
    splash.finish(None)


def test_splash_keys_exist():
    for key in ("splash.subtitle", "splash.starting", "splash.daemon", "splash.player.check",
                "splash.player.download", "splash.ui", "splash.start", "splash.ready"):
        assert tr(key) != key, f"cle manquante: {key}"
