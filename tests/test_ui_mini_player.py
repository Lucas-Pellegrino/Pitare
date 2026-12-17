"""Tests offscreen de la mini-barre de lecture : 3 boutons (réouvrir le lecteur,
kill le lecteur, infos) + vignette/titre. Les contrôles fins (pause/seek/volume…)
sont désormais gérés nativement par mpv."""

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


def test_mini_bar_has_exactly_three_action_buttons(app):
    mini = MiniPlayer()
    assert hasattr(mini, "reopen_btn") and hasattr(mini, "kill_btn") and hasattr(mini, "info_btn")
    for old in ("prev_btn", "play_btn", "next_btn", "progress", "vol", "speed",
                "fs_btn", "queue_btn", "stop_btn"):
        assert not hasattr(mini, old), old


def test_reopen_button_emits(app):
    mini = MiniPlayer()
    mini.set_reopen_enabled(True)  # bouton désactivé tant qu'aucune session n'est vivante
    received = []
    mini.reopen_clicked.connect(lambda: received.append("reopen"))
    mini.reopen_btn.click()
    assert received == ["reopen"]


def test_kill_button_emits(app):
    mini = MiniPlayer()
    received = []
    mini.kill_clicked.connect(lambda: received.append("kill"))
    mini.kill_btn.click()
    assert received == ["kill"]


def test_info_button_emits(app):
    mini = MiniPlayer()
    received = []
    mini.info_clicked.connect(lambda: received.append("info"))
    mini.info_btn.click()
    assert received == ["info"]


def test_reopen_disabled_when_no_live_session(app):
    mini = MiniPlayer()
    assert mini.reopen_btn.isEnabled() is False
    mini.set_reopen_enabled(True)
    assert mini.reopen_btn.isEnabled() is True
    mini.set_reopen_enabled(False)
    assert mini.reopen_btn.isEnabled() is False


def test_show_track_sets_title_and_visible(app):
    mini = MiniPlayer()
    assert mini.isVisible() is False
    mini.show_track("Mon Film 2021")
    assert mini.isVisible() is True
    assert mini.title_label.text() == "Mon Film 2021"


def test_buttons_have_tooltips(app):
    from pitare.i18n import tr

    mini = MiniPlayer()
    assert mini.reopen_btn.toolTip() == tr("mini.reopen")
    assert mini.kill_btn.toolTip() == tr("mini.kill")
    assert mini.info_btn.toolTip() == tr("mini.info")


def test_dl_info_label_updated(app):
    mini = MiniPlayer()
    mini.set_dl_info("42% · ↓3,0 Mo/s · 12 peers")
    assert mini.dl_label.text() == "42% · ↓3,0 Mo/s · 12 peers"


def test_subtitle_button_emits(app):
    mini = MiniPlayer()
    received = []
    mini.sub_clicked.connect(lambda: received.append("cc"))
    mini.sub_btn.click()
    assert received == ["cc"]


def test_subtitle_button_shows_current_lang(app):
    mini = MiniPlayer()
    mini.set_subtitle_state("FR")
    assert mini.sub_btn.text() == "FR"
    mini.set_subtitle_state("")
    assert mini.sub_btn.text() == "CC"
