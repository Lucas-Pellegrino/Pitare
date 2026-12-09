"""Tests offscreen du mini-lecteur : vitesse de lecture et plein ecran."""

import os

import pytest
from PySide6.QtWidgets import QApplication

from pitare.ui.mini_player import MiniPlayer


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def test_speed_combo_emits_speed(app):
    mini = MiniPlayer()
    received = []
    mini.speed_changed.connect(received.append)
    idx = mini.speed.findText("1.5x")
    assert idx >= 0
    mini.speed.setCurrentIndex(idx)
    assert received == [1.5]


def test_fullscreen_button_emits(app):
    mini = MiniPlayer()
    received = []
    mini.fullscreen_clicked.connect(lambda: received.append(True))
    mini.fs_btn.click()
    assert received == [True]


def test_speed_default_is_1x(app):
    mini = MiniPlayer()
    assert mini.speed.currentData() == 1.0


def test_queue_button_emits_and_count(app):
    mini = MiniPlayer()
    received = []
    mini.queue_clicked.connect(lambda: received.append(True))
    mini.set_queue_count(3)
    assert mini.queue_btn.text() == "☰ 3"
    mini.queue_btn.click()
    assert received == [True]
