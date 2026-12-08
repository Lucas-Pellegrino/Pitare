"""Tests offscreen du panneau de detail partage MediaDetailPanel (navigation interne)."""

import os
import time

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import ElementumClient, TorrentResult
from pitare.ui.media_detail_panel import MediaDetailPanel


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen).

    QT_QPA_PLATFORM n'est posée que le temps de la creation de la QApplication :
    posée a l'import du module, elle fuirait sur tous les autres tests (ex.
    test_resources bloque sur une QMessageBox modale en offscreen).
    """
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


class FakeSession:
    """Session factice routée par suffixe d'URL (cf. tests/test_daemon_client.py)."""

    def __init__(self, routes):
        self.routes = routes

    def request(self, method, url, params=None, json=None, timeout=None):
        routes = self.routes

        class Resp:
            status_code = 200

            def json(self):
                for suffix, payload in routes:
                    if url.endswith(suffix):
                        return payload
                raise AssertionError(f"route inconnue: {url}")

        return Resp()


def wait_view(panel, expected, timeout=5.0):
    """Pompe la boucle d'evenements jusqu'a la vue attendue (deadline ~5 s)."""
    deadline = time.monotonic() + timeout
    while panel.view != expected and time.monotonic() < deadline:
        QTest.qWait(50)
    return panel.view == expected


def matrix_streams_route():
    return ("/api/movies/603/streams", [{
        "uri": "magnet:?xt=urn:btih:" + "a" * 40,
        "name": "The.Matrix.1999.1080p",
        "resolution": "1080p",
        "size_bytes": 2_000_000_000,
        "seeds": 100,
        "provider": "YTS",
        "info_hash": "a" * 40,
    }])


def test_panel_navigates_movie_to_streams(app):
    client = ElementumClient(session=FakeSession([matrix_streams_route()]))
    panel = MediaDetailPanel(client)
    media = TorrentResult(title="The Matrix", uri="", media_type="movie", extra={"tmdb_id": 603})
    panel.show_media(media)
    assert wait_view(panel, "streams")
    assert len(panel.streams) == 1
    assert panel.streams[0].title.startswith("The.Matrix")


def test_panel_navigates_show_seasons_episodes_streams(app):
    routes = [
        ("/api/shows/1399", {
            "type": "show", "tmdb_id": 1399, "title": "Game of Thrones",
            "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 10}],
            "number_of_seasons": 8,
        }),
        ("/api/shows/1399/seasons/1", {
            "season_number": 1, "name": "Season 1",
            "episodes": [{"tmdb_id": 62085, "season_number": 1, "episode_number": 1, "name": "Winter Is Coming"}],
        }),
        ("/api/shows/1399/seasons/1/episodes/1/streams", [{
            "uri": "magnet:?xt=urn:btih:" + "b" * 40,
            "name": "GoT.S01E01.Winter.Is.Coming.1080p",
            "resolution": "1080p",
            "info_hash": "b" * 40,
        }]),
    ]
    client = ElementumClient(session=FakeSession(routes))
    panel = MediaDetailPanel(client)
    media = TorrentResult(title="Game of Thrones", uri="", media_type="show", extra={"tmdb_id": 1399})
    panel.show_media(media)
    assert wait_view(panel, "seasons")
    panel.open_season(1)
    assert wait_view(panel, "episodes")
    panel.open_episode(1, 1)
    assert wait_view(panel, "streams")
    assert len(panel.streams) == 1
    assert panel.streams[0].title.startswith("GoT.S01E01")


def test_panel_back_button_returns_to_media(app):
    client = ElementumClient(session=FakeSession([matrix_streams_route()]))
    panel = MediaDetailPanel(client)
    media = TorrentResult(title="The Matrix", uri="", media_type="movie", extra={"tmdb_id": 603})
    panel.show_media(media)
    assert wait_view(panel, "streams")
    panel.back()
    assert panel.view == "media"


def test_search_tab_search_then_media_opens_panel(app):
    from pitare.ui.search_tab import SearchTab

    routes = [
        ("/api/search", {"items": [
            {"type": "movie", "tmdb_id": 603, "title": "The Matrix", "year": 1999, "rating": 8.7},
        ]}),
        matrix_streams_route(),
    ]
    client = ElementumClient(session=FakeSession(routes))
    tab = SearchTab(client)
    tab.type_filter.setCurrentText("film")
    tab.search_input.setText("matrix")
    tab._on_search()
    assert len(tab.results) == 1
    assert tab.table.rowCount() == 1
    tab._on_cell_changed(0)
    assert wait_view(tab.panel, "streams")
    assert len(tab.panel.streams) == 1


def test_catalogue_lists_grid_and_drill_down(app):
    from pitare.ui.catalogue import CatalogueWidget

    routes = [
        ("/api/movies/lists/popular", {"items": [
            {"type": "movie", "tmdb_id": 603, "title": "The Matrix", "year": 1999, "rating": 8.7},
        ]}),
        matrix_streams_route(),
        ("/api/shows/1399", {
            "type": "show", "tmdb_id": 1399, "title": "Game of Thrones",
            "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 10}],
        }),
        ("/api/shows/1399/seasons/1", {
            "season_number": 1, "name": "Season 1",
            "episodes": [{"tmdb_id": 62085, "season_number": 1, "episode_number": 1, "name": "Winter Is Coming"}],
        }),
        ("/api/shows/1399/seasons/1/episodes/1/streams", [{
            "uri": "magnet:?xt=urn:btih:" + "b" * 40, "name": "GoT.S01E01.1080p",
            "resolution": "1080p", "info_hash": "b" * 40,
        }]),
    ]
    client = ElementumClient(session=FakeSession(routes))
    tab = CatalogueWidget(client)
    assert len(tab.all_results) == 1
    assert tab.grid.count() == 1
    tab._on_open() if tab.grid.currentItem() else None
    tab.grid.setCurrentRow(0)
    tab._on_open()
    assert wait_view(tab.panel, "streams")  # film -> streams directement
    # maintenant une serie : on recharge la liste shows
    routes.insert(0, ("/api/shows/lists/popular", {"items": [
        {"type": "show", "tmdb_id": 1399, "title": "Game of Thrones", "year": 2011},
    ]}))
    tab.list_filter.setCurrentIndex(4)  # Series populaires
    assert tab.grid.count() == 1
    tab.grid.setCurrentRow(0)
    tab._on_open()
    assert wait_view(tab.panel, "seasons")
    tab.panel.open_season(1)
    assert wait_view(tab.panel, "episodes")
    tab.panel.open_episode(1, 1)
    assert wait_view(tab.panel, "streams")
    assert len(tab.panel.streams) == 1


def test_main_window_builds_with_tabs(app):
    from pitare.config import load_settings
    from pitare.player import Player
    from pitare.ui.main_window import MainWindow

    client = ElementumClient(session=FakeSession([
        ("/api/system/info", {"version": "stub"}),
        ("/api/search", {"items": []}),
        ("/api/movies/lists/popular", {"items": []}),
    ]))
    window = MainWindow(load_settings(), client, Player("mpv"))
    assert window.stack.count() == 4  # Recherche, Catalogue, Telechargements, Historique
    assert window.stack.widget(0) is window.search_tab
