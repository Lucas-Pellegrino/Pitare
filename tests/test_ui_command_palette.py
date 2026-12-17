"""Tests offscreen de la command palette (Ctrl+K) : ouverture, live search debounce,
actions rapides, activation clavier, fermeture Échap."""

import os
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pitare.config import Settings
from pitare.daemon.client import TorrentResult
from pitare.ui.command_palette import CommandPalette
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
    import pitare.ui.search_tab as st

    monkeypatch.setattr(at.AnimeTab, "reload", lambda self: None)


class FakeClient:
    base_url = "http://127.0.0.1:65220"

    def __init__(self):
        self.search_calls = []

    def ping(self):
        return False

    def health(self):
        return {"online": True, "version": "0.0.1", "providers_enabled": 84,
                "providers_total": 85, "torrents_active": 0}

    def list(self, kind, list_name):
        return []

    def search(self, query):
        self.search_calls.append(query)
        return [TorrentResult(title="The Matrix", uri="", media_type="movie", extra={"tmdb_id": 603})]

    def search_torrents(self, query, progress_cb=None, streams_cb=None):
        return [TorrentResult(title="Matrix.1080p", uri="magnet:?xt=urn:btih:m", media_type="torrent",
                              quality="1080p", seeders=42)]

    def streams_progressive(self, tmdb_id, kind, title="", progress_cb=None, streams_cb=None):
        return []

    def movie(self, tmdb_id):
        return {"tmdb_id": tmdb_id, "title": "The Matrix", "runtime": 136}

    def show(self, tmdb_id, lang=None):
        return {"tmdb_id": tmdb_id, "seasons": []}

    def season(self, tmdb_id, n):
        return {"season_number": n, "episodes": []}


class FakePlayer:
    def __init__(self):
        self.pause_calls = 0

    def play(self, *a, **k):
        pass

    def stop(self):
        pass

    def pause(self, p):
        self.pause_calls += 1

    def get_property(self, name):
        return 0

    def set_volume(self, v):
        pass

    def seek(self, p):
        pass


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.main_window.default_config_dir", lambda: tmp_path)
    w = MainWindow(Settings(), FakeClient(), FakePlayer())
    w.settings.ask_subtitle_language = False
    w.show()
    QTest.qWait(50)
    yield w
    w._status_timer.stop()
    w._daemon_timer.stop()
    w.close()
    w.deleteLater()


def _wait_workers(pal, timeout=5.0):
    deadline = time.monotonic() + timeout
    while pal._workers and time.monotonic() < deadline:
        for w in list(pal._workers.values()):
            if w.isRunning():
                w.wait(100)
        QTest.qWait(20)
    QTest.qWait(50)


def test_palette_actions_when_empty_query(app, window):
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    kinds = [d[0] for d in (i.data(Qt.ItemDataRole.UserRole) for i in [pal.list.item(i) for i in range(pal.list.count())]) if isinstance(d, tuple)]
    assert kinds and all(k == "action" for k in kinds)  # query vide -> que des actions
    assert any(d[1][0] == "goto" for d in [i.data(Qt.ItemDataRole.UserRole) for i in [pal.list.item(i) for i in range(pal.list.count())]] if isinstance(d, tuple))
    pal.close()


def test_palette_live_search_debounced(app, window):
    """Deux frappes rapides = une seule recherche (debounce 300 ms)."""
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    pal.edit.setText("m")
    pal.edit.setText("ma")
    pal.edit.setText("mat")
    QTest.qWait(500)  # debounce écoulé
    _wait_workers(pal)
    assert window.client.search_calls == ["mat"]
    kinds = [pal.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(pal.list.count())]
    assert any(isinstance(d, tuple) and d[0] == "media" and d[1].title == "The Matrix" for d in kinds)
    assert any(isinstance(d, tuple) and d[0] == "torrent" for d in kinds)
    assert any(isinstance(d, tuple) and d[0] == "all" for d in kinds)  # "voir tous les résultats"
    pal.close()


def test_palette_enter_media_opens_detail(app, window):
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    pal.edit.setText("matrix")
    QTest.qWait(500)
    _wait_workers(pal)
    # sélectionne l'item média
    for i in range(pal.list.count()):
        d = pal.list.item(i).data(Qt.ItemDataRole.UserRole)
        if isinstance(d, tuple) and d[0] == "media":
            pal.list.setCurrentRow(i)
            break
    pal._on_return()
    QTest.qWait(50)
    assert window.stack.currentIndex() == 6  # fiche plein écran
    assert not pal.isVisible()
    # attend la fin des workers de la fiche (streams + fiche détaillée) avant teardown
    dp = window.detail_page
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        busy = (dp._worker is not None and dp._worker.isRunning()) or \
               (dp._detail_worker is not None and dp._detail_worker.isRunning())
        if not busy:
            break
        QTest.qWait(30)
    window._on_detail_back()


def test_palette_goto_action(app, window):
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    for i in range(pal.list.count()):
        d = pal.list.item(i).data(Qt.ItemDataRole.UserRole)
        if isinstance(d, tuple) and d[0] == "action" and d[1] == ("goto", "library"):
            pal.list.setCurrentRow(i)
            break
    pal._on_return()
    QTest.qWait(50)
    assert window.stack.currentIndex() == 5  # bibliothèque


def test_palette_escape_closes(app, window):
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    assert pal.isVisible()
    QTest.keyClick(pal.edit, Qt.Key.Key_Escape)
    QTest.qWait(30)
    assert not pal.isVisible()


def test_ctrl_k_opens_palette(app, window, monkeypatch):
    opened = []
    monkeypatch.setattr(CommandPalette, "exec", lambda self: opened.append(self) or 0)
    QTest.keyClick(window, Qt.Key.Key_K, Qt.ControlModifier)
    QTest.qWait(30)
    assert opened and opened[0].edit is not None
    opened[0].close()


def test_palette_paints_own_background_when_translucent(app, window):
    """Régression fond transparent (win32 WA_TranslucentBackground) : la palette peint
    elle-même son fond — même sans aucune règle QSS de fond sur le dialogue."""
    from PySide6.QtGui import QImage, QPainter

    # translucide (win32) : la palette peint elle-même fond + bordure + coins arrondis
    pal = CommandPalette(window)
    pal.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    pal.resize(640, 460)
    img = QImage(pal.size(), QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    pal._paint_background(p)
    p.end()
    c = img.pixelColor(img.width() // 2, img.height() // 2)
    assert c.alpha() > 0, "fond non peint : la palette doit peindre elle-même son fond translucide"
    pal.close()


def test_palette_keyboard_navigation_from_edit(app, window):
    """↑/↓ depuis le champ déplacent la sélection (wrap-around), Home/End aux extrémités."""
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    pal.edit.setText("matrix")
    QTest.qWait(500)
    _wait_workers(pal)
    selectable = [i for i in range(pal.list.count())
                  if pal.list.item(i).flags() & Qt.ItemFlag.ItemIsSelectable]
    assert len(selectable) >= 2
    assert pal.list.currentRow() == selectable[0]  # 1er résultat auto-sélectionné
    QTest.keyClick(pal.edit, Qt.Key.Key_Down)
    assert pal.list.currentRow() == selectable[1]
    QTest.keyClick(pal.edit, Qt.Key.Key_Up)
    assert pal.list.currentRow() == selectable[0]
    QTest.keyClick(pal.edit, Qt.Key.Key_Up)  # wrap -> dernier
    assert pal.list.currentRow() == selectable[-1]
    QTest.keyClick(pal.edit, Qt.Key.Key_Down)  # wrap -> premier
    assert pal.list.currentRow() == selectable[0]
    QTest.keyClick(pal.edit, Qt.Key.Key_End)
    assert pal.list.currentRow() == selectable[-1]
    QTest.keyClick(pal.edit, Qt.Key.Key_Home)
    assert pal.list.currentRow() == selectable[0]
    pal.close()


def test_palette_hover_selects_row(app, window):
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    pal.edit.setText("matrix")
    QTest.qWait(500)
    _wait_workers(pal)
    target = None
    for i in range(pal.list.count()):
        if pal.list.item(i).flags() & Qt.ItemFlag.ItemIsSelectable:
            target = i
            break
    pal.list.itemEntered.emit(pal.list.item(target))
    assert pal.list.currentRow() == target
    pal.close()


def test_palette_rows_have_widget_thumb_and_sub(app, window):
    """Chaque résultat a un PaletteRow : titre + sous-ligne enrichie (type·année / q·seeds·taille)."""
    from pitare.i18n import tr as _tr
    from pitare.ui.command_palette import PaletteRow

    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    pal.edit.setText("matrix")
    QTest.qWait(500)
    _wait_workers(pal)
    seen_media = seen_torrent = False
    for i in range(pal.list.count()):
        item = pal.list.item(i)
        d = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(d, tuple):
            continue
        w = pal.list.itemWidget(item)
        assert isinstance(w, PaletteRow)
        if d[0] == "media":
            seen_media = True
            assert w.title_lbl.text() == "The Matrix"
            assert _tr("kind.movie") in w.sub_lbl.text()
            assert item.data(Qt.ItemDataRole.UserRole + 1) == "poster:603"  # clé vignette
        elif d[0] == "torrent":
            seen_torrent = True
            assert "1080p" in w.sub_lbl.text() and "42" in w.sub_lbl.text()
    assert seen_media and seen_torrent
    pal.close()


def test_palette_empty_state(app, window, monkeypatch):
    from pitare.i18n import tr as _tr

    monkeypatch.setattr(window.client, "search", lambda q: [])
    monkeypatch.setattr(window.client, "search_torrents", lambda q, progress_cb=None, streams_cb=None: [])
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    pal.edit.setText("zzzzrien")
    QTest.qWait(500)
    _wait_workers(pal)
    QTest.qWait(100)
    texts = [pal.list.item(i).text() for i in range(pal.list.count())]
    assert _tr("palette.empty") in texts
    pal.close()


def test_palette_failed_source_discards_pending_and_shows_empty(app, window, monkeypatch):
    """Constat #18 : un échec de source retire la clé de _pending — sinon, quand TOUT
    échoue, _maybe_empty n'est jamais appelé et l'état vide n'apparaît pas."""
    from pitare.daemon.client import DaemonError
    from pitare.i18n import tr as _tr

    def boom(q):
        raise DaemonError("daemon down")

    def boom_torrents(q, progress_cb=None, streams_cb=None):
        raise DaemonError("down")

    monkeypatch.setattr(window.client, "search", boom)
    monkeypatch.setattr(window.client, "search_torrents", boom_torrents)
    pal = CommandPalette(window)
    pal.show()
    pal.edit.setText("zzzz")
    QTest.qWait(500)
    _wait_workers(pal)
    QTest.qWait(100)
    assert pal._pending == set(), "les sources en échec doivent quitter _pending"
    texts = [pal.list.item(i).text() for i in range(pal.list.count())]
    assert _tr("palette.empty") in texts, "état vide attendu quand toutes les sources échouent"
    pal.close()
    pal.deleteLater()


def test_palette_partial_results_deduped(app, window, monkeypatch):
    """Constat #18 : streams_cb branché -> les partiels NDJSON s'affichent, sans doublon
    avec le résultat final identique."""
    from pitare.daemon.client import TorrentResult

    r = TorrentResult(title="Matrix.1080p", uri="magnet:?xt=urn:btih:m", media_type="torrent",
                      quality="1080p", seeders=42)

    def fake_search_torrents(q, progress_cb=None, streams_cb=None):
        if streams_cb:
            streams_cb([r])  # partiel NDJSON
        return [r]           # event final identique

    monkeypatch.setattr(window.client, "search_torrents", fake_search_torrents)
    monkeypatch.setattr(window.client, "search", lambda q: [])
    pal = CommandPalette(window)
    pal.show()
    pal.edit.setText("matrix")
    QTest.qWait(500)
    _wait_workers(pal)
    QTest.qWait(100)
    torrents = [p for k, p in pal._items if k == "torrent"]
    assert len(torrents) == 1, "partiel + final identiques = 1 ligne, pas 2"
    pal.close()
    pal.deleteLater()


def test_palette_stale_generation_results_ignored(app, window, monkeypatch):
    """Les résultats d'une génération remplacée (recherche relancée) sont ignorés."""
    from pitare.daemon.client import TorrentResult

    monkeypatch.setattr(window.client, "search", lambda q: [])
    monkeypatch.setattr(window.client, "search_torrents", lambda q, progress_cb=None, streams_cb=None: [])
    pal = CommandPalette(window)
    pal.show()
    pal.edit.setText("matrix")
    QTest.qWait(500)
    _wait_workers(pal)
    stale = TorrentResult(title="Stale", uri="", media_type="movie", extra={"tmdb_id": 2})
    pal._on_done("tmdb", [stale], pal._search_gen + 1)  # génération périmée
    titles = [pal.list.item(i).text() for i in range(pal.list.count())]
    assert "Stale" not in titles
    pal.close()
    pal.deleteLater()


def test_palette_dialog_has_delete_on_close(app, window, monkeypatch):
    """Constat #18 : WA_DeleteOnClose posé -> les palettes ne s'accumulent pas."""
    from pitare.ui.command_palette import CommandPalette

    opened = []
    monkeypatch.setattr(CommandPalette, "exec", lambda self: opened.append(self) or 0)
    window._open_palette()
    assert opened
    assert opened[0].testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    opened[0].close()


def test_palette_identified_local_result_is_media(app, window, monkeypatch):
    """Un résultat local de la palette rattaché à une œuvre = item média (fiche),
    pas un torrent brut (lecture directe)."""
    from pitare.daemon.client import TorrentResult

    result = TorrentResult(
        title="Série locale", uri="magnet:show", media_type="tv",
        extra={"local": True, "tmdb_id": 42, "work_key": "tmdb:tv:42"},
    )
    monkeypatch.setattr(window, "_local_results_for", lambda query: [result])
    pal = CommandPalette(window)
    added_media, added_torrent = [], []
    monkeypatch.setattr(pal, "_add_media", lambda media, sub_extra="": added_media.append(media))
    monkeypatch.setattr(pal, "_add_torrent", lambda r: added_torrent.append(r))
    monkeypatch.setattr(pal, "_spawn", lambda *args: None)
    monkeypatch.setattr(pal, "_spawn_raw", lambda *args: None)
    pal.edit.setText("série")
    pal._run_search()
    assert added_media == [result]
    assert added_torrent == []
    pal.close()


def test_palette_recent_searches_section(app, window):
    """Requête vide : une section 'Recherches récentes' liste settings.recent_searches (kind 'search')."""
    window.settings.recent_searches = ["big buck bunny", "debian"]
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    items = [pal.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(pal.list.count())]
    searches = [d[1] for d in items if isinstance(d, tuple) and d[0] == "search"]
    assert searches == ["big buck bunny", "debian"]
    pal.close()


def test_palette_recent_search_activation_runs_search(app, window, monkeypatch):
    """Activer une recherche récente bascule sur l'onglet Recherche et lance la requête."""
    window.settings.recent_searches = ["matrix"]
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    called = []
    monkeypatch.setattr(window.search_tab, "run_search", lambda q, local=None: called.append(q))
    for i in range(pal.list.count()):
        d = pal.list.item(i).data(Qt.ItemDataRole.UserRole)
        if isinstance(d, tuple) and d[0] == "search" and d[1] == "matrix":
            pal._on_activated(pal.list.item(i))
            break
    assert called == ["matrix"]
    pal.close()


def test_sidebar_search_edit_return_runs_search(app, window, monkeypatch):
    """Entrée dans le champ de recherche de la sidebar lance la recherche globale et vide le champ."""
    called = []
    monkeypatch.setattr(window, "_on_global_search", lambda q="": called.append(q))
    window.search_edit.setText("dune")
    window.search_edit.returnPressed.emit()
    assert called == ["dune"]
    assert window.search_edit.text() == ""


def test_sidebar_rail_icon_opens_palette(app, window, monkeypatch):
    """En mode rail, le bouton icône loupe de la sidebar ouvre la command palette."""
    opened = []
    monkeypatch.setattr(window, "_open_palette", lambda: opened.append(True))
    window.sidebar.set_collapsed(True)
    assert window.search_edit.isHidden() or not window.search_edit.isVisibleTo(window.sidebar)
    window.sidebar.search_icon_btn.click()
    assert opened == [True]
    window.sidebar.set_collapsed(False)
