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
    assert mini.queue_btn.text() == "3"
    mini.queue_btn.click()
    assert received == [True]


def test_stop_button_has_tooltip(app):
    """m10 : tous les boutons icon-only ont un tooltip + accessibleName."""
    from pitare.ui.mini_player import MiniPlayer

    mini = MiniPlayer()
    assert mini.stop_btn.toolTip() != ""
    assert mini.stop_btn.accessibleName() != ""
    mini.deleteLater()


def test_volume_percent_label(app):
    """p3 : le pourcentage de volume est affiche a cote du slider."""
    from pitare.ui.mini_player import MiniPlayer

    mini = MiniPlayer()
    mini.vol.setValue(42)
    assert mini.vol_label.text() == "42%"
    mini.deleteLater()


def test_mini_player_has_thumb_and_time_labels(app):
    """F9 : vignette 56x32 + labels temps aux extremites de la barre + % lisible."""
    from PySide6.QtWidgets import QLabel

    mp = MiniPlayer()
    thumb = mp.findChild(QLabel, "miniThumb")
    assert thumb is not None and thumb.width() == 56 and thumb.height() == 32
    mp.show_track("Titre")
    mp.set_time(83, 1234)  # 1:23 / 20:34
    assert mp.findChild(QLabel, "timeCur").text() == "1:23"
    assert mp.findChild(QLabel, "timeDur").text() == "20:34"
    # barre: le % reste lisible a droite, label muted
    mp.set_progress(0.42)
    assert mp.findChild(QLabel, "pctLabel").text() == "42%"
    mp.deleteLater()


def test_time_dur_hidden_when_duration_unknown(app):
    """F9 : pas de label duree quand la duree est inconnue (0)."""
    from PySide6.QtWidgets import QLabel

    mp = MiniPlayer()
    mp.set_time(12, 0)
    assert mp.findChild(QLabel, "timeCur").text() == "0:12"
    assert mp.findChild(QLabel, "timeDur").isHidden()
    mp.set_time(12, 60)
    assert not mp.findChild(QLabel, "timeDur").isHidden()
    mp.deleteLater()
