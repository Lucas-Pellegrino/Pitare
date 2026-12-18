"""Tests du câblage lecture de MainWindow : mini-barre réouvrir/kill/infos,
flux sous-titres (0/1/2+ candidats), arrêt complet vs kill du lecteur seul."""

import os

import pytest
from PySide6.QtWidgets import QApplication

from pitare.config import Settings
from pitare.daemon.client import TorrentResult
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


class FakeClient:
    base_url = "http://127.0.0.1:65220"

    def __init__(self):
        self.stopped_sessions = []
        self.session = {"id": "abc", "stream_url": "http://127.0.0.1:65220/api/stream/abc/0?sig=x",
                        "buffer_progress": 80.0, "download_rate": 1024, "peers": 3, "seeds": 9,
                        "state": "ready"}

    def ping(self):
        return False

    def health(self):
        return {"online": True, "version": "0.0.1", "providers_enabled": 84,
                "providers_total": 85, "torrents_active": 0}

    def list(self, kind, list_name):
        return []

    def playback_status(self, session_id, fast=False):
        return dict(self.session)

    def stop_playback(self, session_id):
        self.stopped_sessions.append(session_id)

    # Contrat complet pour anime_tab (ses workers de fond appellent ces methodes
    # pendant la construction de MainWindow — un fake incomplet fait echouer les
    # tests de facon intermitente).
    def genres(self, kind):
        return []

    def discover_params(self):
        return {}

    def discover_page(self, kind, params=None):
        return {"results": []}


class FakePlayer:
    def __init__(self):
        self.played = []
        self.stopped = 0
        self._alive = True

    def play(self, url, sub=None, start_percent=None, subtitle_lang=None):
        self.played.append((url, sub, start_percent))
        self._alive = True

    def stop(self):
        self.stopped += 1
        self._alive = False

    def is_playing(self):
        return self._alive

    def get_property(self, name):
        return 0

    def add_subtitle(self, path):
        pass


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.main_window.default_config_dir", lambda: tmp_path)
    client = FakeClient()
    player = FakePlayer()
    w = MainWindow(Settings(), client, player)
    w.settings.ask_subtitle_language = False
    w._fake_client = client
    w._fake_player = player
    yield w
    w._status_timer.stop()
    w._daemon_timer.stop()
    w.close()
    w.deleteLater()


def _current(w):
    return TorrentResult(title="Movie 2021 1080p", uri="magnet:?xt=urn:btih:" + "c" * 40,
                         media_type="movie", extra={"info_hash": "c" * 40})


def test_kill_player_keeps_daemon_session_and_enables_reopen(window):
    window.session_id = "abc"
    window.current = _current(window)
    window.mini.set_reopen_enabled(False)
    window._kill_player()
    assert window._fake_player.stopped == 1          # mpv fermé
    assert window._fake_client.stopped_sessions == []  # daemon PAS arrêté
    assert window.session_id == "abc"                # session conservée
    assert window.mini.reopen_btn.isEnabled() is True  # réouvrable


def test_reopen_player_relaunches_on_session_stream_url(window):
    window.session_id = "abc"
    window.current = _current(window)
    window._fake_player._alive = False  # lecteur mort
    window._reopen_player()
    assert window._fake_player.played, "player.play doit être appelé"
    url, sub, start = window._fake_player.played[0]
    assert url == "http://127.0.0.1:65220/api/stream/abc/0?sig=x"
    assert window.mini.reopen_btn.isEnabled() is False


def test_on_stop_stops_daemon_and_player(window):
    window.session_id = "abc"
    window.current = _current(window)
    window.mini.set_reopen_enabled(True)
    window._on_stop()
    assert window._fake_client.stopped_sessions == ["abc"]
    assert window.session_id is None
    assert window._fake_player.stopped == 1
    assert window.mini.reopen_btn.isEnabled() is False
    assert window.mini.isVisible() is False


def test_on_sub_candidates_zero_toasts_none(window, monkeypatch):
    notified = []
    monkeypatch.setattr(window, "notify", lambda msg, kind="info": notified.append((msg, kind)))
    window._on_sub_candidates([])
    from pitare.i18n import tr
    assert (tr("toast.subtitle_none"), "info") in notified


def test_on_sub_candidates_single_result_downloads_directly(window, monkeypatch):
    called = []
    monkeypatch.setattr(window, "_download_chosen_job", lambda sub: called.append(sub))
    cand = object()
    window._on_sub_candidates([cand])
    assert called == [cand]  # auto si 1 seul résultat, pas de picker


def test_on_sub_candidates_multiple_opens_picker_and_downloads_choice(window, monkeypatch):
    import pitare.ui.main_window as mw
    called = []
    monkeypatch.setattr(window, "_download_chosen_job", lambda sub: called.append(sub))
    cands = [object(), object()]

    class FakeDlg:
        def __init__(self, candidates, parent=None):
            self.candidates = candidates

        def raise_(self):
            pass

        def activateWindow(self):
            pass

        def exec(self):
            return 1

        def selected(self):
            return self.candidates[1], False

    monkeypatch.setattr("pitare.ui.subtitle_dialog.SubtitlePickerDialog", FakeDlg)
    # le import local dans _on_sub_candidates passe par le module subtitle_dialog
    import pitare.ui.subtitle_dialog as sd
    monkeypatch.setattr(sd, "SubtitlePickerDialog", FakeDlg)
    window._on_sub_candidates(cands)
    assert called == [cands[1]]


def test_sub_state_label_from_path(window, tmp_path):
    window._sub_path = tmp_path / "Movie 2021 1080p.fr.srt"
    assert window._sub_state_label() == "FR"
    window._sub_path = None
    window._sub_candidates = []
    window._sub_thread = None
    assert window._sub_state_label() == "-"


def test_poll_pushes_dl_info_and_subtitle_lang_to_mini_bar(window):
    window.session_id = "abc"
    window.current = _current(window)
    window._sub_path = None
    session = {"buffer_progress": 42.5, "download_rate": 3 * 1024 * 1024, "peers": 12, "seeds": 54, "state": "ready"}
    window._on_poll_done((session, 10.0, 100.0))
    assert "42%" in window.mini.dl_label.text()  # round(42.5)=42 (arrondi bancaire)
    assert "12" in window.mini.dl_label.text()
    assert window.mini.sub_btn.text() == "CC"  # aucun sous-titre actif
    window._sub_path = "/tmp/x/Movie.fr.srt"
    window._on_poll_done((session, 10.0, 100.0))
    assert window.mini.sub_btn.text() == "FR"


def test_mini_sub_button_connected_to_picker(window, monkeypatch):
    called = []
    monkeypatch.setattr(window, "_pick_subtitles_for_current", lambda *a: called.append(1))
    window.mini.sub_btn.click()
    assert called == [1]


def test_on_play_failed_loggue_le_message(window, caplog):
    """Un échec de lecture doit finir dans pitare.log via _on_play_failed lui-même
    (avant : toast seulement ; le log offscreen de warn() ne compte pas — en usage
    réel non-offscreen il n'existe pas)."""
    import logging
    with caplog.at_level(logging.WARNING, logger="pitare"):
        window._on_play_failed(window._play_generation, "delai d'attente du flux depasse")
    assert any(r.funcName == "_on_play_failed" and "delai d'attente du flux depasse" in r.getMessage()
               for r in caplog.records), "échec de lecture non logué par _on_play_failed"


def test_play_done_perime_loggue_remplacement(window, caplog):
    """Une lecture remplacée/annulée (gen périmée) doit être visible dans les logs."""
    import logging
    with caplog.at_level(logging.INFO, logger="pitare"):
        window._on_play_done(window._play_generation + 1, None, _current(window), {"id": "x"}, None, None, None)
    assert any("remplac" in r.getMessage() or "tardif" in r.getMessage() or "annul" in r.getMessage()
               for r in caplog.records)
