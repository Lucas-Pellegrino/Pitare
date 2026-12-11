"""Tests offscreen : sections repliables de la recherche + garde anti double lancement.

- un double-clic sur la table torrents ne doit emettre play_requested qu'une fois
  (Qt emet doubleClicked ET cellActivated pour un meme double-clic)
- les sections de resultats sont repliables (chevron) ; les sections catalogue
  affichent une ligne horizontale scrollable (carrousel) avec un mode grille
"""

import os
import time

import pytest
from PySide6.QtCore import QModelIndex
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QListWidget

from pitare.daemon.client import ElementumClient, TorrentResult


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


@pytest.fixture(autouse=True)
def _no_anime_network(monkeypatch):
    import pitare.ui.search_tab as st

    monkeypatch.setattr(st, "search_anime", lambda *a, **k: [])


class FakeSession:
    def __init__(self, routes):
        self.routes = routes

    def request(self, method, url, params=None, json=None, timeout=None, stream=False):
        for route in self.routes:
            if not url.endswith(route[0]):
                continue
            payload = route[1]

            class Resp:
                status_code = 200
                headers = {}

                def json(self):
                    return payload

            return Resp()
        raise AssertionError(f"route inconnue: {url}")


def wait_search(tab, timeout=5.0):
    deadline = time.monotonic() + timeout
    while tab._workers and time.monotonic() < deadline:
        for w in list(tab._workers.values()):
            if w.isRunning():
                w.wait(200)
        QTest.qWait(20)
    QTest.qWait(50)
    return not tab._workers and not tab._loading


def make_tab():
    from pitare.ui.search_tab import SearchTab

    routes = [
        ("/api/search", {"items": [
            {"type": "movie", "tmdb_id": 603, "title": "The Matrix", "year": 1999, "rating": 8.7},
            {"type": "movie", "tmdb_id": 604, "title": "The Matrix Reloaded", "year": 2003, "rating": 7.2},
        ]}),
        ("/api/search/torrents", [
            {"uri": "magnet:?xt=urn:btih:" + "a" * 40, "name": "Zeta.1080p", "resolution": "1080p",
             "size_bytes": 100, "seeds": 5, "info_hash": "a" * 40},
        ]),
    ]
    tab = SearchTab(ElementumClient(session=FakeSession(routes)))
    tab.current_query = "matrix"
    tab._on_search()
    assert wait_search(tab)
    return tab


# --- anti double lancement ---------------------------------------------------


def test_raw_table_double_click_emits_play_once(app):
    """Qt emet doubleClicked ET cellActivated pour un meme double-clic :
    une seule lecture doit etre demandee."""
    tab = make_tab()
    played = []
    tab.play_requested.connect(played.append)
    tab.table.setCurrentCell(0, 0)
    tab.table.doubleClicked.emit(QModelIndex())
    tab.table.cellActivated.emit(0, 0)
    assert len(played) == 1


def test_open_handlers_debounced(app):
    """Deux appels rapproches du meme handler (double-clic) : un seul traitement."""
    tab = make_tab()
    played = []
    tab.play_requested.connect(played.append)
    tab.table.setCurrentCell(0, 0)
    tab._on_open_raw()
    tab._on_open_raw()
    assert len(played) == 1


def test_play_ignored_while_handshake_running(app, monkeypatch):
    """MainWindow._play ignore un second lancement si un handshake est deja en cours."""
    from pitare.config import load_settings
    from pitare.player import Player
    from pitare.ui.main_window import MainWindow

    client = ElementumClient(session=FakeSession([
        ("/api/system/info", {"version": "stub"}),
        ("/api/providers", []),
        ("/api/torrents", {"torrents": []}),
        ("/api/search", {"items": []}),
        ("/api/movies/lists/popular", {"items": []}),
        ("/api/shows/lists/popular", {"items": []}),
    ]))
    window = MainWindow(load_settings(), client, Player("mpv"))
    window.settings.ask_subtitle_language = False  # pas de dialogue modal en test
    started = []
    monkeypatch.setattr(window, "_start_play_worker", lambda *a, **k: started.append(a))

    class Running:
        def isRunning(self):
            return True

    window._play_worker = Running()
    window._play(TorrentResult(title="X", uri="magnet:?xt=urn:btih:" + "b" * 40, media_type="movie"))
    assert started == []  # handshake en cours : on ignore
    window._play_worker = None
    window._play(TorrentResult(title="X", uri="magnet:?xt=urn:btih:" + "b" * 40, media_type="movie"))
    assert len(started) == 1
    window._stop_play_workers()
    window.close()
    window.deleteLater()
    QTest.qWait(50)


# --- sections repliables + carrousel -----------------------------------------


def test_catalog_section_collapsible(app):
    tab = make_tab()
    assert tab.grid.count() == 2
    assert tab.sec_media.isVisibleTo(tab)
    tab.sec_media.set_collapsed(True)
    assert tab.sec_media.is_collapsed()
    assert not tab.grid.isVisibleTo(tab)  # contenu masque
    assert tab.sec_media.header.isVisibleTo(tab)  # le header reste visible
    tab.sec_media.set_collapsed(False)
    assert not tab.sec_media.is_collapsed()
    assert tab.grid.isVisibleTo(tab)


def test_catalog_section_defaults_to_carousel_row(app):
    """Section catalogue : une seule ligne de cards scrollable horizontalement."""
    from pitare.ui.thumbnails import CARD_SIZE

    tab = make_tab()
    assert tab.grid.flow() == QListWidget.Flow.LeftToRight
    assert not tab.sec_media.is_grid_mode()
    assert tab.grid.maximumHeight() <= CARD_SIZE.height() + 40  # hauteur ~ 1 carte
    tab.sec_media.set_grid_mode(True)  # "tout afficher" -> grille complete
    assert tab.sec_media.is_grid_mode()
    assert tab.grid.flow() == QListWidget.Flow.TopToBottom


def test_raw_section_collapsible(app):
    tab = make_tab()
    assert tab.table.isVisibleTo(tab)
    tab.sec_raw.set_collapsed(True)
    assert not tab.table.isVisibleTo(tab)
    tab.sec_raw.set_collapsed(False)
    assert tab.table.isVisibleTo(tab)


def test_section_header_shows_title_only(app):
    """Le header affiche le titre de section seul (le compteur global reste en haut)."""
    from pitare.i18n import tr

    tab = make_tab()
    assert tab.sec_media.header.title_label.text() == tr("search.section.media")
    assert tab.sec_raw.header.title_label.text() == tr("search.section.torrents")


def test_collapse_survives_rerender(app):
    """Replier une section puis relancer une recherche conserve l'etat replie."""
    tab = make_tab()
    tab.sec_media.set_collapsed(True)
    tab._on_search(keep_local=True)
    assert wait_search(tab)
    assert tab.sec_media.is_collapsed()
    assert not tab.grid.isVisibleTo(tab)


def test_collapse_animated(app):
    """Le collapse animé met l'état à jour immédiatement et termine à body caché/visible."""
    from PySide6.QtWidgets import QWidget

    from pitare.ui.section import CollapsibleSection

    sec = CollapsibleSection("Test")
    sec.add_body(QWidget())
    sec.resize(600, 400)
    sec.show()
    QTest.qWait(30)
    sec.set_collapsed_animated(True)
    assert sec.is_collapsed()  # état immédiat
    QTest.qWait(320)  # fin de l'anim (200 ms)
    assert not sec.body.isVisibleTo(sec)
    sec.set_collapsed_animated(False)
    QTest.qWait(320)
    assert sec.body.isVisibleTo(sec)
    sec.close()


def test_skeletons_shown_during_loading(app):
    """Pendant une recherche sans résultats encore arrivés, les skeletons shimmer s'affichent."""
    tab = make_tab()
    tab.results = []
    tab.tmdb_results = []
    tab.anime_results = []
    tab._local_results = []
    tab._loading = False
    tab._render()
    assert not tab.skeletons.isVisibleTo(tab)
    tab._set_loading(True, "Recherche…")
    assert tab.skeletons.isVisibleTo(tab)  # loading et aucun résultat -> shimmer
    assert not tab.scroll.isVisibleTo(tab)
    tab._set_loading(False)
    assert not tab.skeletons.isVisibleTo(tab)
    tab.close()


def test_hover_preview_poster_to_backdrop(app):
    """R14 : au survol, la carte passe du poster au backdrop (cache mémoire), et revient au leave."""
    from PySide6.QtGui import QPixmap

    tab = make_tab()
    grid = tab.grid
    item = grid.item(0)
    assert item is not None
    original_icon = item.icon()
    bd = QPixmap(200, 267)
    bd.fill()
    tab.loader.mem["bd:test"] = bd
    tab._card_hover[id(item)] = (item, "bd:test")
    tab._hover_preview(grid, item)
    assert not item.icon().isNull() and item.icon().cacheKey() != original_icon.cacheKey()
    tab._hover_preview(None, None)  # leave -> restaure le poster
    assert item.icon().cacheKey() == original_icon.cacheKey()
    tab.close()
