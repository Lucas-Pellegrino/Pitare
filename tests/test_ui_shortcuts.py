"""Tests offscreen des raccourcis clavier globaux de MainWindow (Ctrl+F, Echap, Espace)."""

import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pitare.config import Settings
from pitare.daemon.client import TorrentResult
from pitare.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


@pytest.fixture(autouse=True)
def _no_anime_network(monkeypatch):
    """MainWindow construit AnimeTab (chargement discover en thread) : on neutralise
    le chargement pour eviter un QThread orphelin / un appel reseau au teardown."""
    import pitare.ui.anime_tab as at

    monkeypatch.setattr(at.AnimeTab, "reload", lambda self: None)


class FakeClient:
    base_url = "http://127.0.0.1:65220"

    def ping(self):
        return False

    def health(self):
        return {"online": True, "version": "0.0.1", "providers_enabled": 84,
                "providers_total": 85, "torrents_active": 2}

    def list(self, kind, list_name):
        return []

    def streams(self, tmdb_id, media_type="movie", season=None, episode=None, title=""):
        # titre conforme au garde auto-next : contient le titre de la série et le SxxEyy
        return [TorrentResult(title="GoT S01E03 1080p", uri="magnet:?next")]


class FakePlayer:
    def __init__(self):
        self.paused = False
        self.stopped = False
        self.pause_calls = 0

    def play(self, *a, **k):
        pass

    def stop(self):
        self.stopped = True

    def pause(self, p):
        self.paused = p
        self.pause_calls += 1

    def get_property(self, name):
        if name == "pause":
            return self.paused
        return 0

    def set_volume(self, v):
        pass

    def seek(self, p):
        pass


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.main_window.default_config_dir", lambda: tmp_path)
    w = MainWindow(Settings(), FakeClient(), FakePlayer())
    w.settings.ask_subtitle_language = False  # pas de dialogue modal en test
    w.show()
    QApplication.setActiveWindow(w)  # u14: offscreen, activateWindow() ne rend pas toujours la fenetre active
    w.activateWindow()
    QTest.qWait(50)
    yield w
    w._status_timer.stop()
    w._daemon_timer.stop()
    w.close()
    w.deleteLater()


def test_ctrl_f_focus_search(app, window, monkeypatch):
    """Ctrl+F ouvre la command palette et focusse son champ."""
    from pitare.ui.command_palette import CommandPalette
    opened = []
    monkeypatch.setattr(CommandPalette, "exec", lambda self: opened.append(self) or 0)
    # u14: fenetre active forcee + focus residuel d'un autre module efface (sinon le
    # shortcut Ctrl+F n'est pas declenche quand un autre widget a garde la fenetre active)
    QApplication.setActiveWindow(window)
    fw = QApplication.focusWidget()
    if fw is not None and not window.isAncestorOf(fw):
        fw.clearFocus()
    QTest.qWait(20)
    QTest.keyClick(window, Qt.Key.Key_F, Qt.ControlModifier)
    QTest.qWait(50)
    assert opened and opened[0].edit is not None
    opened[0].close()


def test_space_toggles_pause_when_mini_visible(app, window):
    window.mini.show_track("t")
    assert window.mini.isVisible()
    window.setFocus()  # focus hors champ de saisie
    window._on_space()
    assert window.player.pause_calls == 1


def test_space_ignored_while_typing_in_search(app, window):
    from PySide6.QtWidgets import QLineEdit
    field = QLineEdit(window)
    field.show()
    field.setFocus()
    QTest.qWait(20)
    window._on_space()
    assert window.player.pause_calls == 0
    field.close()


def test_escape_cancels_busy_overlay_without_stopping(app, window):
    from pitare.ui.main_window import _PlayWorker

    # vrai worker (non démarré) : _on_escape appelle cancel_worker (flag + disconnect)
    window._play_worker = _PlayWorker(lambda progress_cb=None: ({"id": "x"}, None))
    window._show_busy("chargement")
    assert window.busy_overlay.isVisible()
    window._on_escape()
    assert not window.busy_overlay.isVisible()
    assert window._play_worker is None
    assert not window.player.stopped


def test_escape_does_not_stop_playback_when_idle(app, window):
    """M5 : Echap ne stoppe plus la lecture — seul le bouton Stop le fait."""
    window.session_id = "abc"
    window._on_escape()
    assert not window.player.stopped
    assert window.session_id == "abc"


def test_escape_goes_back_from_detail_page(app, window):
    window._detail_return_row = 1
    window.stack.setCurrentIndex(6)
    window._on_escape()
    assert window.stack.currentIndex() == 1
    assert not window.player.stopped


def test_detail_return_row_survives_reentry_from_detail(app, window, monkeypatch):
    """Ouvrir une fiche depuis une fiche (Ctrl+K, filmographie) ne doit pas
    ecraser la vue d'origine : 'Precedent' doit toujours quitter la fiche."""
    first = TorrentResult(title="Film A", uri="", media_type="movie", extra={"tmdb_id": 1})
    second = TorrentResult(title="Film B", uri="", media_type="movie", extra={"tmdb_id": 2})
    monkeypatch.setattr(window.detail_page, "show_media", lambda result, **k: None)
    window.stack.setCurrentIndex(0)
    window._show_detail(first)
    assert window._detail_return_row == 0
    window._show_detail(second)
    assert window._detail_return_row == 0
    window._on_detail_back()
    assert window.stack.currentIndex() == 0


def test_open_history_work_detail_uses_show_branch(app, window, monkeypatch):
    """Ouvrir depuis Historique une œuvre de série doit produire media_type='tv'
    (branche saisons), pas 'history' (branche film)."""
    opened = []
    monkeypatch.setattr(window, "_show_detail", opened.append)
    window._open_work_detail({
        "work_key": "tmdb:tv:42", "title": "GoT", "kind": "tv",
        "tmdb_id": 42, "poster": "poster.jpg",
    })
    assert len(opened) == 1
    assert opened[0].media_type == "tv"
    assert opened[0].extra["tmdb_id"] == 42


def test_open_work_detail_parses_work_key_when_metadata_incomplete(app, window, monkeypatch):
    """Une œuvre ancienne/incomplète (work_key + last_title seuls, sans tmdb_id/kind
    renseignés) doit s'ouvrir avec le titre lisible et l'id parsé depuis work_key —
    pas le titre technique 'tmdb:tv:42' ni tmdb_id=0."""
    opened = []
    monkeypatch.setattr(window, "_show_detail", opened.append)
    window._open_work_detail({"work_key": "tmdb:tv:42", "last_title": "GoT"})
    assert len(opened) == 1
    r = opened[0]
    assert r.title == "GoT"
    assert r.media_type == "tv"
    assert r.extra["tmdb_id"] == 42


def test_open_work_detail_tolerates_legacy_anilist_work_key(app, window, monkeypatch):
    """work_key legacy 'anilist:<id>' (migration hors code) : la fiche s'ouvre sans
    plantage, kind 'tv' (alias anime->tv), aucun anilist_id propagé (2026-12-17)."""
    opened = []
    monkeypatch.setattr(window, "_show_detail", opened.append)
    window._open_work_detail({"work_key": "anilist:99", "last_title": "Anime X"})
    assert len(opened) == 1
    r = opened[0]
    assert r.title == "Anime X"
    assert r.media_type == "tv"
    assert r.extra["tmdb_id"] == 0
    assert "anilist_id" not in r.extra


def test_ctrl_section_shortcuts_leave_detail(app, window):
    """Ctrl+L/D/H vont à leur section même quand une fiche détail est affichée
    (avant : AttributeError sur setCurrentRow, la fiche restait à l'écran)."""
    for key, expected_row in (
        (Qt.Key.Key_L, 0),
        (Qt.Key.Key_D, 3),
        (Qt.Key.Key_H, 4),
    ):
        window.stack.setCurrentIndex(6)
        QApplication.setActiveWindow(window)
        QTest.keyClick(window, key, Qt.ControlModifier)
        QTest.qWait(30)
        assert window.stack.currentIndex() == expected_row


def test_active_section_request_leaves_detail(app, window):
    """Revenir à la section déjà active (clic sidebar ou raccourci) quitte la fiche."""
    window.sidebar.set_current(0)
    window.stack.setCurrentIndex(6)
    window.sidebar.list.itemPressed.emit(window.sidebar.list.item(0))
    assert window.stack.currentIndex() == 0
    window.stack.setCurrentIndex(6)
    window.sidebar.set_current(0)
    assert window.stack.currentIndex() == 0


def test_alt_left_uses_detail_internal_back(app, window, monkeypatch):
    """Alt+Left appelle le back interne de la fiche (même sémantique que Echap)."""
    called = []
    monkeypatch.setattr(window.detail_page, "back", lambda: called.append(True))
    window.stack.setCurrentIndex(6)
    QApplication.setActiveWindow(window)
    QTest.keyClick(window, Qt.Key.Key_Left, Qt.AltModifier)
    QTest.qWait(30)
    assert called == [True]


def test_enqueue_updates_queue_button_and_entries(app, window):
    window._enqueue(TorrentResult(title="A", uri="magnet:?a"))
    window._enqueue(TorrentResult(title="B", uri="magnet:?b"))
    assert window.mini.queue_btn.text() == "2"
    assert [window.queue_panel.list.item(i).text() for i in range(window.queue_panel.list.count())] == ["A", "B"]
    window._clear_queue()
    assert window.queue == []
    assert window.mini.queue_btn.text() == "0"
    assert window.queue_panel.list.count() == 0


def test_auto_next_episode_uses_current_media_not_detail_page(app, window, monkeypatch):
    """Constat #5 : l'auto-next part du média EN COURS (self.current), pas de la
    fiche affichée — après une lecture lancée depuis la bibliothèque, la fiche
    ouverte peut être une autre œuvre."""
    import time

    played = []
    monkeypatch.setattr(window, "_play", lambda r, **k: played.append(r))
    # la fiche affichée dit S05E05 / tmdb 999 (piège) ; le média en cours est S01E02
    window.detail_page.next_episode = lambda: (5, 5)
    window.detail_page._tmdb_id = lambda: 999
    window.detail_page.current_title = lambda: "Autre oeuvre"
    window.current = TorrentResult(title="GoT S01E02", uri="magnet:?x", media_type="episode",
                                   extra={"tmdb_id": 1399, "season": 1, "episode": 2})
    window._try_auto_next_episode()
    deadline = time.monotonic() + 5
    while not played and time.monotonic() < deadline:
        QTest.qWait(50)
    assert len(played) == 1
    assert played[0].title == "GoT S01E03 1080p"
    assert played[0].extra.get("season") == 1 and played[0].extra.get("episode") == 3  # depuis current
    w = window._auto_next_worker  # attendre la fin reelle du thread (pas de QThread orphelin)
    if w is not None:
        w.wait(2000)


def test_daemon_health_button_shows_summary(app, window):
    window._refresh_daemon_label()
    assert "0.0.1" in window.daemon_label.text()
    assert "84/85" in window.daemon_label.text()
    texts = window._daemon_health_menu_texts()
    assert any("2" in t for t in texts)  # torrents actifs
    assert window.client.base_url in texts


def test_window_geometry_persisted_and_restored(app, tmp_path, monkeypatch):
    """m11 : taille/position de la fenetre persistées (saveGeometry/restoreGeometry)."""
    from PySide6.QtCore import QByteArray

    from pitare.config import Settings, load_settings

    monkeypatch.setattr("pitare.ui.main_window.default_config_dir", lambda: tmp_path)
    w = MainWindow(Settings(), FakeClient(), FakePlayer())
    w.resize(1000, 650)
    w.close()  # closeEvent persiste la geometrie dans settings.json
    w.deleteLater()
    s = load_settings(tmp_path / "settings.json")
    assert s.window_geometry, "la geometrie doit etre sauvee a la fermeture"
    # a la reconstruction, la geometrie sauvegardee est restituee (offscreen clampe
    # la taille affichee : on espionne l'appel plutot que la taille finale)
    calls = []
    monkeypatch.setattr(MainWindow, "restoreGeometry", lambda self, b: calls.append(bytes(b.toBase64()).decode("ascii")))
    w2 = MainWindow(s, FakeClient(), FakePlayer())
    assert calls == [s.window_geometry]
    w2.close()
    w2.deleteLater()


def test_no_resume_toast_at_launch(app, window):
    """Le toast « reprendre » au lancement est supprimé (la section Reprendre de
    l'accueil suffit) : aucune notification de reprise ne part au démarrage,
    même avec une lecture en cours dans l'historique."""
    window.library.record_play("magnet:?r=1", "Film En Cours", 0.4)
    notified = []
    window.notify = lambda msg, kind="info", **kw: notified.append((msg, kind))
    QTest.qWait(1500)  # l'ancien QTimer.singleShot(1200) aurait déclenché d'ici
    assert not any("Film En Cours" in msg for msg, _ in notified)


def test_queue_panel_syncs_with_main_window_queue(app, window):
    """Lot D : le panneau file d'attente reflete self.queue (ajout/lecture/retrait)."""
    window._enqueue(TorrentResult(title="A", uri="magnet:?a"))
    window._enqueue(TorrentResult(title="B", uri="magnet:?b"))
    assert window.queue_panel.list.count() == 2
    assert window.mini.queue_btn.text() == "2"
    window._play_queued(0)
    assert window.queue_panel.list.count() == 1
    assert window.queue_panel.list.item(0).text() == "B"
    window.queue_panel.remove_at(0)  # retrait depuis le panneau -> self.queue aussi
    assert window.queue == []
    assert window.queue_panel.list.count() == 0
    assert window.mini.queue_btn.text() == "0"


def test_play_done_passes_subtitle_lang_to_player(app, window):
    """Task 3 : la langue de sous-titres configuree est transmise au lecteur."""
    calls = []
    window.player.play = lambda *a, **k: calls.append((a, k))
    window.settings.subtitle_language = "fr"
    window._on_play_done(
        window._play_generation, None, TorrentResult(title="T", uri="magnet:?t"),
        {"id": "s1", "stream_url": "http://x/v.mp4"},
        "/tmp/sub.fr.srt", None, None,
    )
    assert calls, "player.play doit etre appele"
    a, k = calls[0]
    assert k.get("subtitle_lang") == "fr"
    assert a[1] == "/tmp/sub.fr.srt"  # sous-titre telecharge passe au lecteur


def test_subtitle_downloaded_shows_toast(app, window):
    """Task 4 : quand un sous-titre est telecharge, un toast l'indique."""
    notified = []
    window.notify = lambda msg, kind="info": notified.append((msg, kind))
    window.player.play = lambda *a, **k: None
    window.settings.subtitle_language = "fr"
    window._on_play_done(
        window._play_generation, None, TorrentResult(title="T", uri="magnet:?t"),
        {"id": "s1", "stream_url": "http://x/v.mp4"},
        "/tmp/sub.fr.srt", None, None,
    )
    assert any("fr" in msg for msg, _ in notified)


def test_no_subtitle_no_toast(app, window):
    notified = []
    window.notify = lambda msg, kind="info": notified.append((msg, kind))
    window.player.play = lambda *a, **k: None
    window._on_play_done(
        window._play_generation, None, TorrentResult(title="T", uri="magnet:?t"),
        {"id": "s1", "stream_url": "http://x/v.mp4"},
        None, None, None,
    )
    assert not any("sous-titre" in msg.lower() or "subtitle" in msg.lower() for msg, _ in notified)


def test_ctrl_f_focuses_global_search(app, window, monkeypatch):
    """A1 : Ctrl+F ouvre la command palette (la barre de recherche du haut est remplacée)."""
    from pitare.ui.command_palette import CommandPalette
    opened = []
    monkeypatch.setattr(CommandPalette, "exec", lambda self: opened.append(self) or 0)
    QTest.keyClick(window, Qt.Key.Key_F, Qt.ControlModifier)
    QTest.qWait(30)
    assert opened
    opened[0].close()


def test_next_episode_falls_back_to_multi_query(app, window, monkeypatch):
    """Si le chemin TMDB structuré ne renvoie aucun stream, 'Épisode suivant'
    relance en multi-queries (SxxEyy + numéro absolu calculé depuis les saisons)."""
    calls = []

    class SpyClient(window.client.__class__):
        def show(self, tmdb_id, lang=None):
            return {"seasons": [{"season_number": 1, "episode_count": 12},
                                {"season_number": 2, "episode_count": 24}]}

        def streams(self, tmdb_id, media_type="movie", season=None, episode=None, title=""):
            return []  # rien en structuré -> fallback attendu

        def streams_progressive_multi(self, title, season, episode, alt_titles=None, absolute=None,
                                      progress_cb=None, streams_cb=None):
            calls.append({"title": title, "season": season, "episode": episode, "absolute": absolute})
            return [TorrentResult(title="Fallback S02E03", uri="magnet:?fb")]

    window.client = SpyClient()
    played = []
    monkeypatch.setattr(window, "_play", lambda r, **k: played.append(r))
    window.library.set_tracking("tmdb:tv:1", True, title="Naruto", kind="tv", tmdb_id=1)
    for ep in range(1, 13):  # saison 1 entièrement vue -> prochain = S02E01
        window.library.mark_episode_watched("tmdb:tv:1", 1, ep)
    window.library.mark_episode_watched("tmdb:tv:1", 2, 1)
    window.library.mark_episode_watched("tmdb:tv:1", 2, 2)
    work = window.library.work("tmdb:tv:1")
    # saison 2 épisode 3 -> absolu = 12 + 3 = 15
    window._play_next_episode(work)
    import time
    from PySide6.QtTest import QTest
    deadline = time.monotonic() + 5
    while not calls and time.monotonic() < deadline:
        QTest.qWait(30)
    assert calls, "le fallback multi-query doit etre déclenché"
    assert calls[0]["absolute"] == 15
    assert calls[0]["season"] == 2 and calls[0]["episode"] == 3
    # constat #2 : le worker retournait un TorrentResult nu -> _PlayWorker déballait
    # un couple et plantait (TypeError -> failed) : la lecture ne partait jamais.
    deadline = time.monotonic() + 5
    while not played and time.monotonic() < deadline:
        QTest.qWait(30)
    assert played, "le stream trouvé doit déclencher _play"
    assert played[0].uri == "magnet:?fb"
    w = window._auto_next_worker
    if w is not None:
        w.wait(2000)


def test_sidebar_collapses_to_rail_and_persists(app, window):
    """R12 : le bouton replie la sidebar en rail (64px, labels masqués) et persiste le choix."""
    assert window.sidebar.width() == 224
    saved = []
    window.sidebar._on_toggle = lambda c: saved.append(c)
    window.sidebar.set_collapsed(True)
    assert window.sidebar.width() == 64
    assert window.sidebar.is_collapsed()
    assert window.sidebar._nav_items[0][0].text() == ""  # label masqué en rail
    assert saved == [True]
    window.sidebar.set_collapsed(False)
    assert window.sidebar.width() == 224
    assert window.sidebar._nav_items[0][0].text() != ""


def test_sidebar_badges(app, window):
    """R13 : set_badge affiche/enlève un compteur sur l'item."""
    window.sidebar.set_badge(5, "3")
    assert window.sidebar._badges.get(5) == "3"
    assert window.sidebar._badge_labels[5].isVisibleTo(window.sidebar.list.viewport())
    window.sidebar.set_badge(5, None)
    assert 5 not in window.sidebar._badges


def test_dwm_noop_safe_offscreen(app):
    """R11 : apply_win11_chrome est un no-op sûr hors Win11 (ne plante jamais)."""
    from pitare.ui.dwm import apply_win11_chrome, is_win11
    assert apply_win11_chrome(0) is False  # hwnd nul
    assert isinstance(is_win11(), bool)
    # avec un vrai hwnd offscreen : ne doit pas lever
    from PySide6.QtWidgets import QWidget

    w = QWidget()
    w.show()
    apply_win11_chrome(int(w.winId()))
    w.close()


def test_next_episode_fallback_sends_alt_titles(app, window, monkeypatch):
    """Le fallback multi-query envoie aussi les titres alternatifs de la fiche
    (original_title + titre EN via lang=en), comme la fiche détail : sans eux, la
    recherche ne part qu'en titre localise -> 0 torrent pour les series TMDB."""
    calls = []

    class SpyClient(window.client.__class__):
        def show(self, tmdb_id, lang=None):
            if lang == "en":
                return {"title": "Naruto EN", "original_title": "ナルト"}
            return {"title": "Naruto", "original_title": "ナルト",
                    "seasons": [{"season_number": 1, "episode_count": 12}]}

        def streams(self, *a, **k):
            return []  # rien en structuré -> fallback attendu

        def streams_progressive_multi(self, title, season, episode, alt_titles=None, absolute=None,
                                    progress_cb=None, streams_cb=None, **kw):
            calls.append({"alt_titles": alt_titles, "absolute": absolute,
                          "season": season, "episode": episode})
            return [TorrentResult(title="Fallback", uri="magnet:?fb")]

    window.client = SpyClient()
    window.library.set_tracking("tmdb:tv:9", True, title="Naruto", kind="tv", tmdb_id=9)
    window.library.mark_episode_watched("tmdb:tv:9", 1, 1)  # prochain = S01E02
    work = window.library.work("tmdb:tv:9")
    window._play_next_episode(work)
    import time
    deadline = time.monotonic() + 5
    while not calls and time.monotonic() < deadline:
        QTest.qWait(30)
    assert calls, "le fallback multi-query doit etre déclenché"
    w = window._auto_next_worker
    if w is not None:
        w.wait(2000)

    alts = calls[0]["alt_titles"] or []
    assert "Naruto EN" in alts, alts      # titre EN (lang=en) de la fiche
    assert "ナルト" in alts, alts            # titre original
    assert calls[0]["season"] == 1 and calls[0]["episode"] == 2


def test_escape_then_late_worker_done_does_not_start_playback(app, window, monkeypatch):
    """Constat #3 : après Échap, un worker de lecture qui termine tard ne doit
    PAS démarrer le player (bump de génération + cancel_worker)."""
    import threading

    release = threading.Event()
    calls = []
    window.player.play = lambda *a, **k: calls.append(a)
    window.settings.subtitle_language = ""
    window.settings.subtitle_fallback_language = ""  # pas de thread sous-titre

    class SlowClient(FakeClient):
        def play(self, *a, **k):
            release.wait(5)
            return {"id": "s1", "state": "ready", "stream_url": "http://x/v.mp4"}

    window.client = SlowClient()
    window._start_play_worker(TorrentResult(title="T", uri="magnet:?t", extra={}), None)
    window._show_busy("chargement")  # _play le fait ; _start_play_worker seul non
    assert window._play_worker is not None and window.busy_overlay.isVisible()
    window._on_escape()  # annule le handshake en cours
    assert window._play_worker is None
    assert not window.busy_overlay.isVisible()
    release.set()  # le worker termine APRÈS l'annulation
    import time
    deadline = time.monotonic() + 5
    while window._graveyard and time.monotonic() < deadline:  # attend la fin réelle (pas de QThread en vol au teardown)
        QTest.qWait(30)
    assert not calls, "le player ne doit pas démarrer après Échap"


def test_play_done_stale_generation_ignored(app, window, monkeypatch):
    """Un done d'une ancienne génération (worker remplacé) ne lance pas le player."""
    calls = []
    window.player.play = lambda *a, **k: calls.append(a)
    stale = window._play_generation + 1  # génération future = jamais émise pour ce worker
    window._on_play_done(
        stale, None, TorrentResult(title="T", uri="magnet:?t"),
        {"id": "s1", "state": "ready", "stream_url": "http://x/v.mp4"},
        None, None, None,
    )
    assert not calls


def test_play_entry_keeps_work_metadata(app, window, monkeypatch):
    """Constat #4 : la reprise depuis l'historique conserve type/ids/poster/saison
    (avant : TorrentResult(title, uri) nu -> work_key local:<uri>)."""
    captured = []
    monkeypatch.setattr(window, "_play", lambda r, **k: captured.append((r, k)))
    entry = {"uri": "magnet:?e", "title": "Ep", "progress": 0.4, "kind": "tv",
             "tmdb_id": 42, "poster": "http://p", "season": 1, "episode": 2,
             "work_key": "tmdb:tv:42"}
    window._play_entry(entry)
    assert captured
    r, k = captured[0]
    assert r.extra.get("tmdb_id") == 42 and r.extra.get("season") == 1
    assert r.extra.get("work_key") == "tmdb:tv:42" and r.extra.get("poster") == "http://p"
    assert k.get("start_percent") == 40.0


def test_poll_done_records_work_metadata(app, window):
    """Constat #4 : record_play embarque title/kind/tmdb_id/poster/saison/épisode,
    pour que l'historique rattache la lecture à la bonne œuvre."""
    window.session_id = "s1"
    window.player.get_property = lambda n: {"time-pos": 50.0, "duration": 100.0}[n]
    window.current = TorrentResult(title="Ep 2", uri="magnet:?e", media_type="episode",
                                   extra={"tmdb_id": 42, "season": 1, "episode": 2,
                                          "poster": "http://p"})
    window._on_poll_done(({"buffer_progress": 50}, 50.0, 100.0))
    entry = window.library.history()[0]
    assert entry["work_key"] == "tmdb:tv:42"
    w = window.library.work("tmdb:tv:42")
    assert w.get("tmdb_id") == 42 and w.get("poster") == "http://p"
    assert w.get("last_season") == 1 and w.get("last_episode") == 2


def test_auto_next_rejects_offtopic_stream(app, window, monkeypatch):
    """Garde auto-next : si le meilleur stream ne correspond pas au média en cours
    (score de titre < seuil ou pas de SxxEyy), RIEN n'est lu automatiquement."""
    import time

    played = []
    monkeypatch.setattr(window, "_play", lambda r, **k: played.append(r))
    monkeypatch.setattr(window.client, "streams",
                        lambda *a, **k: [TorrentResult(title="Zeta News S01E03 1080p", uri="magnet:?bad")])
    window.current = TorrentResult(title="GoT S01E02", uri="magnet:?x", media_type="episode",
                                   extra={"tmdb_id": 1399, "season": 1, "episode": 2})
    window._try_auto_next_episode()
    deadline = time.monotonic() + 5
    while window._auto_next_worker is not None and not window._auto_next_worker.isFinished() and time.monotonic() < deadline:
        QTest.qWait(50)
    w = window._auto_next_worker
    if w is not None:
        w.wait(2000)
    assert played == []
