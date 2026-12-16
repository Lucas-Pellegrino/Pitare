"""Menu du badge daemon : action « Vérifier tous les providers » (check manuel)."""

import os

import pytest
from PySide6.QtWidgets import QApplication

from pitare.config import Settings
from pitare.i18n import tr
from pitare.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


@pytest.fixture(autouse=True)
def _no_anime_network(monkeypatch):
    import pitare.ui.anime_tab as at

    monkeypatch.setattr(at.AnimeTab, "reload", lambda self: None)
    monkeypatch.setattr(at, "genre_collection", lambda **k: [])


class FakeClient:
    base_url = "http://127.0.0.1:65220"

    def ping(self):
        return False

    def health(self):
        return {"online": True, "version": "0.0.1", "providers_enabled": 84,
                "providers_total": 85, "torrents_active": 2}

    def list(self, kind, list_name):
        return []


class FakePlayer:
    def play(self, *a, **k):
        pass

    def stop(self):
        pass

    def get_property(self, name):
        return 0

    def set_volume(self, v):
        pass


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.main_window.default_config_dir", lambda: tmp_path)
    w = MainWindow(Settings(), FakeClient(), FakePlayer())
    w.settings.ask_subtitle_language = False
    w.show()
    yield w
    w._status_timer.stop()
    w._daemon_timer.stop()
    w.close()
    w.deleteLater()


def test_daemon_menu_has_check_providers_action(window):
    """Le menu du badge daemon propose 'Vérifier tous les providers' (helper direct)."""
    items = window._daemon_menu_items()
    texts = [t for t, _en, _cb in items]
    assert tr("daemon.health.check_providers") in texts
    check = next((t, en, cb) for t, en, cb in items if t == tr("daemon.health.check_providers"))
    assert check[1] is True and check[2] == window._check_providers
    # les lignes de santé restent en premier, non cliquables
    assert texts[0] == tr("daemon.health.version").format(version="0.0.1") or not items[0][1]


def test_on_check_done_notifies_recap(window, monkeypatch):
    """_on_check_done affiche le récap et rafraîchit le badge."""
    notified = []
    refreshed = []
    monkeypatch.setattr(window, "notify", lambda msg, kind="info": notified.append((msg, kind)))
    monkeypatch.setattr(window, "_refresh_daemon_label", lambda: refreshed.append(True))
    window._on_check_done({"checked": 4, "ok": 1, "empty": 1, "failed": 2,
                           "disabled": ["1337x", "ygg"], "reenabled": []})
    assert notified == [(tr("daemon.check.done").format(checked=4, ok=2, failed=2), "warning")]
    assert refreshed == [True]


def test_on_check_done_empty_is_error(window, monkeypatch):
    notified = []
    monkeypatch.setattr(window, "notify", lambda msg, kind="info": notified.append((msg, kind)))
    monkeypatch.setattr(window, "_refresh_daemon_label", lambda: None)
    window._on_check_done({"checked": 0, "ok": 0, "empty": 0, "failed": 0,
                           "disabled": [], "reenabled": []})
    assert notified == [(tr("daemon.check.fail"), "error")]
