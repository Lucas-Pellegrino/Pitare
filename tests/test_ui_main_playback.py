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
        self._exit = 0
        self.start_paused_flags = []
        self.pause_calls = []
        self.supports_resume_preheat = False

    def play(self, url, sub=None, start_percent=None, subtitle_lang=None, start_paused=False):
        self.played.append((url, sub, start_percent))
        self.start_paused_flags.append(start_paused)
        self._alive = True

    def pause(self, value=True):
        self.pause_calls.append(value)

    def stop(self):
        self.stopped += 1
        self._alive = False

    def is_playing(self):
        return self._alive

    def exit_code(self):
        return self._exit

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


def test_kill_player_keeps_status_timer_as_session_keepalive(window):
    """Fermer mpv ne doit pas laisser le reaper daemon supprimer la session sous 60 s."""
    window.session_id = "abc"
    window.current = _current(window)
    window._status_timer.start()
    window._kill_player()
    assert window._status_timer.isActive(), "le poll keepalive est arrêté alors que la session doit rester réouvrable"
    assert window.session_id == "abc"


def test_reopen_player_session_reaped_cleans_local_state(window, monkeypatch):
    """404 du daemon : ne pas relancer mpv sur une URL morte et purger l'état local."""
    from pitare.daemon.client import DaemonError
    from pitare.i18n import tr

    window.session_id = "abc"
    window.current = _current(window)
    window.mini.set_reopen_enabled(True)
    window._status_timer.start()
    notified = []
    monkeypatch.setattr(window, "notify", lambda msg, kind="info": notified.append((msg, kind)))

    def gone(session_id, fast=False):
        raise DaemonError("session not found", status=404)

    monkeypatch.setattr(window._fake_client, "playback_status", gone)
    before = len(window._fake_player.played)
    window._reopen_player()
    assert len(window._fake_player.played) == before
    assert window.session_id is None
    assert not window.mini.reopen_btn.isEnabled()
    assert not window._status_timer.isActive()
    assert (tr("play.session_expired"), "error") in notified


def test_reopen_player_other_daemon_error_keeps_session(window, monkeypatch):
    """Une erreur transitoire autre que 404 ne doit pas purger une session peut-être vivante."""
    from pitare.daemon.client import DaemonError
    from pitare.i18n import tr

    window.session_id = "abc"
    window.current = _current(window)
    notified = []
    monkeypatch.setattr(window, "notify", lambda msg, kind="info": notified.append((msg, kind)))

    def unavailable(session_id, fast=False):
        raise DaemonError("erreur daemon (500)", status=500)

    monkeypatch.setattr(window._fake_client, "playback_status", unavailable)
    window._reopen_player()
    assert window.session_id == "abc"
    assert not window._fake_player.played
    assert (tr("play.no_stream_body"), "error") in notified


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


def test_choosing_file_une_seule_video_auto_selectionne(window, monkeypatch):
    """P1 : choosing_file avec 1 seule vidéo → auto-sélection (pas de faux « no stream »)."""
    calls = []
    monkeypatch.setattr(window, "_start_play_worker", lambda *a, **k: calls.append((a, k)))
    session = {"id": "s1", "state": "choosing_file",
               "files": [{"index": 3, "name": "film.mkv", "size_bytes": 1000}]}
    window._on_play_done(window._play_generation, None, _current(window), session, None, None, None)
    assert calls and calls[0][1].get("file_index") == 3, "auto-sélection du fichier unique absente"


def test_choosing_file_zero_video_message_explicite(window, monkeypatch, caplog):
    """P1 : choosing_file sans vidéo → WARNING logué + dialogue explicite (plus de fall-through muet)."""
    import logging
    warns = []
    monkeypatch.setattr("pitare.ui.main_window.warn", lambda *a: warns.append(a))
    session = {"id": "s1", "state": "choosing_file",
               "files": [{"index": 0, "name": "setup.exe", "size_bytes": 1000}]}
    with caplog.at_level(logging.WARNING, logger="pitare"):
        window._on_play_done(window._play_generation, None, _current(window), session, None, None, None)
    assert warns, "aucun dialogue d'erreur affiché"
    assert any("choosing_file" in r.getMessage() for r in caplog.records), "cas 0 vidéo non logué"


def test_choosing_file_picker_loggue(window, monkeypatch, caplog):
    """P1 : l'affichage puis l'annulation du picker de fichiers sont logués."""
    import logging
    import pitare.ui.episode_dialog as ed

    class FakeDialog:
        selected_index = None

        def __init__(self, title, videos, parent):
            pass

        def exec(self):
            return False  # l'utilisateur annule

    monkeypatch.setattr(ed, "EpisodeDialog", FakeDialog)
    session = {"id": "s1", "state": "choosing_file",
               "files": [{"index": 0, "name": "a.mkv", "size_bytes": 1},
                         {"index": 1, "name": "b.mkv", "size_bytes": 2}]}
    with caplog.at_level(logging.INFO, logger="pitare"):
        window._on_play_done(window._play_generation, None, _current(window), session, None, None, None)
    msgs = [r.getMessage() for r in caplog.records]
    assert any("picker" in m for m in msgs), "picker non logué"


def test_on_daemon_ready_retries_anime_genres_and_caps(window, monkeypatch):
    """daemon-ready doit réparer les deux fetchs anime échoués au démarrage."""
    calls = []
    monkeypatch.setattr(window.anime_tab, "ensure_genres", lambda: calls.append("genres"), raising=False)
    monkeypatch.setattr(window.anime_tab, "ensure_discover_caps", lambda: calls.append("caps"))
    monkeypatch.setattr(window.films, "ensure_genres", lambda: None)
    monkeypatch.setattr(window.series, "ensure_genres", lambda: None)
    monkeypatch.setattr(window.search_tab, "_load_media_genres", lambda: None)
    window._on_daemon_ready()
    assert calls == ["genres", "caps"]


def test_poll_done_lecteur_mort_anormal_nettoie_session(window, caplog):
    """P2 : lecteur mort anormalement (exit != 0) → session nettoyée + WARNING, fin du poll."""
    import logging
    window.session_id = "sess-dead"
    window._status_timer.start()
    window._fake_player._alive = False
    window._fake_player._exit = 2
    with caplog.at_level(logging.WARNING, logger="pitare"):
        window._on_poll_done(({"id": "sess-dead", "state": "ready"}, 0.0, 0.0))
    assert window.session_id is None, "session morte toujours pollée"
    assert not window._status_timer.isActive()
    assert any("lecteur mort" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("exit_code", [0, None])
def test_poll_done_player_dead_ne_enregistre_pas_de_progression(window, monkeypatch, exit_code):
    """mpv mort/fermé : keepalive possible, mais jamais de ratio déduit du buffer."""
    window.session_id = "sess-ok"
    window.current = _current(window)
    window._fake_player._alive = False
    window._fake_player._exit = exit_code
    records = []
    monkeypatch.setattr(window.library, "record_play", lambda *a, **k: records.append((a, k)))
    window._on_poll_done(({"id": "sess-ok", "state": "ready", "buffer_progress": 100}, 0.0, 0.0))
    assert window.session_id == "sess-ok"
    assert records == [], "une progression a été enregistrée alors que mpv est mort"
    assert window.mini.reopen_btn.isEnabled() is True


def test_poll_status_404_purge_session(window, monkeypatch):
    """Un 404 pendant le keepalive doit purger la session sans attendre un clic Réouvrir."""
    import time
    from PySide6.QtTest import QTest
    from pitare.daemon.client import DaemonError
    from pitare.i18n import tr

    window.session_id = "abc"
    window.current = _current(window)
    window._status_timer.start()
    window.mini.set_reopen_enabled(True)
    notified = []
    monkeypatch.setattr(window, "notify", lambda msg, kind="info": notified.append((msg, kind)))

    def gone(session_id, fast=False):
        raise DaemonError("session not found", status=404)

    monkeypatch.setattr(window._fake_client, "playback_status", gone)
    window._poll_status()
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and window.session_id is not None:
        QTest.qWait(20)
    assert window.session_id is None
    assert not window._status_timer.isActive()
    assert not window.mini.reopen_btn.isEnabled()
    assert (tr("play.session_expired"), "error") in notified


def test_poll_stale_404_ne_purge_pas_la_nouvelle_session(window, monkeypatch):
    """Un 404 tardif de la session A ne doit jamais purger la session B."""
    import threading
    from PySide6.QtTest import QTest
    from pitare.daemon.client import DaemonError

    started = threading.Event()
    release = threading.Event()

    def slow_gone(session_id, fast=False):
        started.set()
        release.wait(2)
        raise DaemonError("session not found", status=404)

    monkeypatch.setattr(window._fake_client, "playback_status", slow_gone)
    notified = []
    monkeypatch.setattr(window, "notify", lambda msg, kind="info": notified.append((msg, kind)))
    window.session_id = "session-A"
    window.current = _current(window)
    window._poll_status()
    assert started.wait(1), "le worker de la session A n'a pas démarré"
    window.session_id = "session-B"
    window._status_timer.start()
    window.mini.set_reopen_enabled(True)
    release.set()
    QTest.qWait(250)
    assert window.session_id == "session-B"
    assert window._status_timer.isActive()
    assert window.mini.reopen_btn.isEnabled()
    assert notified == []


def test_poll_errors_are_logged_once_per_unique_message(window, caplog):
    """Une erreur transitoire reste visible sans spammer le log toutes les 2 s."""
    import logging
    from pitare.daemon.client import DaemonError

    window.session_id = "abc"
    assert callable(getattr(window, "_on_playback_poll_error", None))
    with caplog.at_level(logging.WARNING, logger="pitare"):
        window._on_playback_poll_error(DaemonError("erreur daemon (500)", status=500))
        window._on_playback_poll_error(DaemonError("erreur daemon (500)", status=500))
    assert window.session_id == "abc"
    messages = [r.getMessage() for r in caplog.records if "poll status" in r.getMessage()]
    assert len(messages) == 1


def test_poll_done_quit_normal_conserve_session(window):
    """P2 : quit normal du lecteur (exit 0) → session conservée (fonctionnalité réouvrir)."""
    window.session_id = "sess-ok"
    window._fake_player._alive = False
    window._fake_player._exit = 0
    window._on_poll_done(({"id": "sess-ok", "state": "ready"}, 0.0, 0.0))
    assert window.session_id == "sess-ok", "session perdue à tort sur quit normal"


def test_poll_done_logs_live_metrics_and_throttles(window, caplog):
    """Les mesures live permettent de comparer mpv et daemon sans seek manuel."""
    import logging

    window.session_id = "abc"
    window.current = _current(window)
    window._last_playback_log = 0.0
    session = {"buffer_progress": 42.0, "download_rate": 3 * 1024 * 1024,
               "peers": 12, "seeds": 54, "state": "ready"}
    with caplog.at_level(logging.INFO, logger="pitare"):
        window._on_poll_done((session, 10.0, 100.0))
        window._on_poll_done((session, 11.0, 100.0))
    messages = [r.getMessage() for r in caplog.records if "play: live" in r.getMessage()]
    assert len(messages) == 1, "une trace toutes les ~6 s est attendue, pas une à chaque poll"
    assert "sid=abc" in messages[0]
    assert "pos=10.0/100.0" in messages[0]
    assert "buffer=42%" in messages[0]
    assert "rate=3145728" in messages[0]
    assert "peers=12" in messages[0]
    assert "seeds=54" in messages[0]


def test_poll_status_collects_cache_diagnostics_in_worker(window, monkeypatch):
    """Le cache mpv doit être lu dans le worker, jamais dans le thread UI."""
    import time
    from PySide6.QtTest import QTest

    seen = []
    monkeypatch.setattr(window, "_on_poll_done", lambda payload: seen.append(payload))
    properties = {"time-pos": 12.0, "duration": 100.0,
                  "demuxer-cache-duration": 4.5, "paused-for-cache": True,
                  "demuxer-cache-state": {"underrun": False}}
    monkeypatch.setattr(window._fake_player, "get_property", lambda name: properties.get(name))
    window.session_id = "abc"
    window._poll_status()
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and (not seen or window._poll_worker is not None):
        QTest.qWait(20)
    assert seen, "le worker de poll n'a pas rendu de résultat"
    assert window._poll_worker is None, "le worker doit être terminé avant le teardown"
    payload = seen[0]
    assert len(payload) == 5, "les diagnostics mpv ne sont pas transmises au slot UI"
    sid, session, pos, dur, diagnostics = payload
    assert sid == "abc"
    assert (pos, dur) == (12.0, 100.0)
    assert diagnostics == {"cache_seconds": 4.5, "paused_for_cache": True, "underrun": False}


def test_poll_done_logs_cache_diagnostics(window, caplog):
    """La trace live doit distinguer un cache mpv vide d'un daemon qui ne fournit plus."""
    import logging

    window.session_id = "abc"
    window.current = _current(window)
    window._last_playback_log = 0.0
    session = {"buffer_progress": 42.0, "download_rate": 1024,
               "peers": 12, "seeds": 54, "state": "ready"}
    diagnostics = {"cache_seconds": 4.5, "paused_for_cache": True}
    with caplog.at_level(logging.INFO, logger="pitare"):
        window._on_poll_done(("abc", session, 12.0, 100.0, diagnostics))
    messages = [r.getMessage() for r in caplog.records if "play: live" in r.getMessage()]
    assert len(messages) == 1
    assert "cache=4.5s" in messages[0]
    assert "paused_for_cache=True" in messages[0]


def test_start_play_worker_resolves_resume_once_for_post_and_player(window, monkeypatch):
    import time
    from PySide6.QtTest import QTest

    seen = {}
    monkeypatch.setattr("pitare.ui.main_window.resume_percent", lambda library, uri: 24.8)

    def fake_play(*args, **kwargs):
        seen["post"] = kwargs["start_percent"]
        return {"id": "s1", "state": "ready", "stream_url": "http://127.0.0.1/s"}

    monkeypatch.setattr(window.client, "play", fake_play, raising=False)
    monkeypatch.setattr(window, "_on_play_done",
                        lambda *args: seen.setdefault("done", args))
    window._start_play_worker(_current(window), None, ask_sub=False)
    assert window._play_worker.wait(1000)
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and "done" not in seen:
        QTest.qWait(20)
    assert seen["post"] == 24.8
    assert seen["done"][5] == 24.8  # start_percent transmis au callback player


def _arm_preheat(window, cache, underrun, deadline=None):
    import time
    window.session_id = "abc"
    window.current = _current(window)
    window._preheat_sid = "abc"
    window._preheat_deadline = deadline if deadline is not None else time.monotonic() + 120
    window._fake_player._alive = True
    window._fake_player.supports_resume_preheat = True
    return ("abc", {"state": "ready", "buffer_progress": 100}, 439.0, 1772.0,
            {"cache_seconds": cache, "paused_for_cache": underrun, "underrun": underrun})


def test_preheat_waits_and_never_records_progress(window, monkeypatch):
    records = []
    monkeypatch.setattr(window.library, "record_play", lambda *a, **k: records.append((a, k)))
    payload = _arm_preheat(window, cache=5.0, underrun=True)
    window._on_poll_done(payload)
    assert window._fake_player.pause_calls == []
    assert window._preheat_sid == "abc"
    assert records == []


def test_preheat_unpauses_only_at_valid_threshold(window, monkeypatch):
    from pitare.i18n import tr
    notified = []
    monkeypatch.setattr(window, "notify", lambda msg, kind="info": notified.append((msg, kind)))
    payload = _arm_preheat(window, cache=30.0, underrun=False)
    window._on_poll_done(payload)
    assert window._fake_player.pause_calls == [False]
    assert window._preheat_sid is None
    expected = tr("toast.play_started").format(title=window.current.title)
    assert any(msg == expected for msg, _ in notified)


def test_preheat_underrun_blocks_even_with_large_cache(window):
    payload = _arm_preheat(window, cache=50.0, underrun=True)
    window._on_poll_done(payload)
    assert window._fake_player.pause_calls == []
    assert window._preheat_sid == "abc"


def test_preheat_timeout_cleans_session_without_progress(window, monkeypatch):
    import time
    from pitare.i18n import tr
    records = []
    warnings = []
    monkeypatch.setattr(window.library, "record_play", lambda *a, **k: records.append((a, k)))
    monkeypatch.setattr("pitare.ui.main_window.warn", lambda *args: warnings.append(args))
    payload = _arm_preheat(window, cache=0.0, underrun=True,
                           deadline=time.monotonic() - 1)
    window._on_poll_done(payload)
    assert window.session_id is None
    assert window._preheat_sid is None
    assert window._fake_client.stopped_sessions == ["abc"]
    assert window._fake_player.stopped == 1
    assert records == []
    assert any(tr("play.preheat_timeout") in str(args) for args in warnings)


def test_resume_launch_defers_started_toast(window, monkeypatch):
    from pitare.i18n import tr
    notified = []
    monkeypatch.setattr(window, "notify", lambda msg, kind="info": notified.append((msg, kind)))
    window._fake_player.supports_resume_preheat = True
    session = {"id": "abc", "state": "ready", "stream_url": "http://127.0.0.1/s"}
    window._on_play_done(window._play_generation, None, _current(window), session,
                         None, 24.8, None)
    assert window._fake_player.start_paused_flags[-1] is True
    assert getattr(window, "_preheat_sid", None) == "abc"
    expected = tr("toast.play_started").format(title=window.current.title)
    assert all(msg != expected for msg, _ in notified)


def test_vlc_resume_launch_keeps_current_behavior(window, monkeypatch):
    notified = []
    monkeypatch.setattr(window, "notify", lambda msg, kind="info": notified.append((msg, kind)))
    window._fake_player.supports_resume_preheat = False
    session = {"id": "abc", "state": "ready", "stream_url": "http://127.0.0.1/s"}
    window._on_play_done(window._play_generation, None, _current(window), session,
                         None, 24.8, None)
    assert window._fake_player.start_paused_flags[-1] is False
    assert getattr(window, "_preheat_sid", None) is None


def test_preheat_stale_sid_does_not_unpause(window):
    payload = _arm_preheat(window, cache=50.0, underrun=False)
    payload = ("old", *payload[1:])
    window.session_id = "new"
    window._preheat_sid = "new"
    window._on_poll_done(payload)
    assert window._fake_player.pause_calls == []
    assert window._preheat_sid == "new"


def test_reopen_resume_starts_preheat(window, monkeypatch):
    from pitare.i18n import tr
    notified = []
    monkeypatch.setattr(window, "notify", lambda msg, kind="info": notified.append((msg, kind)))
    monkeypatch.setattr("pitare.ui.main_window.resume_percent", lambda library, uri: 24.8)
    window.session_id = "abc"
    window.current = _current(window)
    window._fake_player.supports_resume_preheat = True
    window._reopen_player()
    assert window._fake_player.start_paused_flags[-1] is True
    assert getattr(window, "_preheat_sid", None) == "abc"
    expected = tr("toast.play_started").format(title=window.current.title)
    assert all(msg != expected for msg, _ in notified)
