"""Tests offscreen de la page detail plein ecran MediaDetailPage et des onglets Recherche/Catalogue."""

import json
import os
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import ElementumClient, TorrentResult
from pitare.ui.media_detail_page import MediaDetailPage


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


@pytest.fixture(autouse=True)
def _no_anime_network(monkeypatch):
    """MainWindow construit AnimeTab et SearchTab (recherche AniList en thread) :
    on neutralise pour eviter un QThread orphelin / un appel reseau au teardown."""
    import pitare.ui.anime_tab as at
    import pitare.ui.search_tab as st

    monkeypatch.setattr(at.AnimeTab, "reload", lambda self: None)
    monkeypatch.setattr(at, "genre_collection", lambda **k: [])
    monkeypatch.setattr(st, "search_anime", lambda *a, **k: [])


class FakeSession:
    """Session factice routée par suffixe d'URL (cf. tests/test_daemon_client.py).

    Route 2-uplet (suffix, payload) : réponse JSON classique.
    Route 3-uplet (suffix, query_substr, lines) : réponse NDJSON streamée
    (Content-Type x-ndjson + iter_lines), filtrée sur params["query"].
    """

    def __init__(self, routes):
        self.routes = routes

    def request(self, method, url, params=None, json=None, timeout=None, stream=False):
        for route in self.routes:
            suffix = route[0]
            if not url.endswith(suffix):
                continue
            if len(route) > 2:
                q = (params or {}).get("query", "")
                if route[1] not in q:
                    continue

                class NDJSONResp:
                    status_code = 200
                    headers = {"Content-Type": "application/x-ndjson"}

                    def iter_lines(self, decode_unicode=False):
                        return iter(route[2])

                return NDJSONResp()

            payload = route[1]

            class Resp:
                status_code = 200
                headers = {}

                def json(self):
                    return payload

            return Resp()
        raise AssertionError(f"route inconnue: {url}")


def ndjson_route(query_substr, streams):
    """Route NDJSON pour /api/search/torrents : event final 'results' avec les streams."""
    lines = ['{"type":"results","streams":' + json.dumps(streams) + '}']
    return ("/api/search/torrents", query_substr, lines)


def wait_view(page, expected, timeout=5.0):
    """Attend la vue attendue : wait bloquant sur le worker + pompage pour delivrer les signaux.
    Pour les vues de liste (seasons/episodes/streams), attend aussi que le fetch soit
    termine (etat ready) : la vue passe desormais immediatement au debut du fetch."""
    deadline = time.monotonic() + timeout
    def done():
        return page.view == expected and (expected not in ("seasons", "episodes", "streams") or page._list_state == "ready")
    while not done() and time.monotonic() < deadline:
        w = page._worker
        if w is not None and w.isRunning():
            w.wait(200)
        QTest.qWait(20)
    return done()


def wait_search(tab, timeout=5.0):
    """Attend la fin de tous les workers de recherche (wait bloquant, puis pompage)."""
    deadline = time.monotonic() + timeout
    while tab._workers and time.monotonic() < deadline:
        for w in list(tab._workers.values()):
            if w.isRunning():
                w.wait(200)
        QTest.qWait(20)
    QTest.qWait(50)
    return not tab._workers and not tab._loading


def wait_catalogue(tab, timeout=5.0):
    """Attend la fin du worker de chargement de liste du catalogue."""
    deadline = time.monotonic() + timeout
    while tab._worker is not None and time.monotonic() < deadline:
        w = tab._worker
        if w.isRunning():
            w.wait(200)
        QTest.qWait(20)
    QTest.qWait(50)
    return tab._worker is None


def matrix_streams_route():
    return ndjson_route("The Matrix", [{
        "uri": "magnet:?xt=urn:btih:" + "a" * 40,
        "name": "The.Matrix.1999.1080p",
        "resolution": "1080p",
        "size_bytes": 2_000_000_000,
        "seeds": 100,
        "provider": "YTS",
        "info_hash": "a" * 40,
    }])


def test_page_navigates_movie_to_streams(app):
    client = ElementumClient(session=FakeSession([matrix_streams_route()]))
    page = MediaDetailPage(client)
    media = TorrentResult(title="The Matrix", uri="", media_type="movie", extra={"tmdb_id": 603})
    page.show_media(media)
    assert wait_view(page, "streams")
    assert len(page.streams) == 1
    assert page.streams[0].title.startswith("The.Matrix")


def test_page_navigates_show_seasons_episodes_streams(app):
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
        ndjson_route("S01E01", [{
            "uri": "magnet:?xt=urn:btih:" + "b" * 40,
            "name": "GoT.S01E01.Winter.Is.Coming.1080p",
            "resolution": "1080p",
            "info_hash": "b" * 40,
        }]),
    ]

    client = ElementumClient(session=FakeSession(routes))
    page = MediaDetailPage(client)
    media = TorrentResult(title="Game of Thrones", uri="", media_type="show", extra={"tmdb_id": 1399})
    page.show_media(media)
    assert wait_view(page, "seasons")
    page.open_season(1)
    assert wait_view(page, "episodes")
    page.open_episode(1, 1)
    assert wait_view(page, "streams")
    assert len(page.streams) == 1
    assert page.streams[0].title.startswith("GoT.S01E01")


def test_next_episode_sequence(app):
    routes = [
        ("/api/shows/1399", {"type": "show", "tmdb_id": 1399, "title": "Game of Thrones",
                             "seasons": [{"season_number": 1, "episode_count": 3}]}),
        ("/api/shows/1399/seasons/1", {"season_number": 1, "episodes": [
            {"episode_number": 1, "name": "E1"}, {"episode_number": 2, "name": "E2"},
            {"episode_number": 3, "name": "E3"}]}),
        ndjson_route("S01E01", []),
        ndjson_route("S01E02", []),
        ndjson_route("S01E03", []),
    ]
    client = ElementumClient(session=FakeSession(routes))
    page = MediaDetailPage(client)
    page.show_media(TorrentResult(title="GoT", uri="", media_type="show", extra={"tmdb_id": 1399}))
    assert wait_view(page, "seasons")
    page.open_season(1)
    assert wait_view(page, "episodes")
    assert page.next_episode() is None  # aucun episode ouvert
    page.open_episode(1, 2)
    assert wait_view(page, "streams")
    assert page.next_episode() == (1, 3)
    page.open_episode(1, 3)
    assert wait_view(page, "streams")
    assert page.next_episode() is None  # dernier episode de la saison


def test_page_streams_rendered_as_sortable_table(app):
    client = ElementumClient(session=FakeSession([
        ndjson_route("The Matrix", [
            {"uri": "magnet:?xt=urn:btih:" + "a" * 40, "name": "Matrix.1080p", "resolution": "1080p",
             "size_bytes": 2_000_000_000, "seeds": 100, "provider": "YTS", "info_hash": "a" * 40},
            {"uri": "magnet:?xt=urn:btih:" + "b" * 40, "name": "Matrix.720p", "resolution": "720p",
             "size_bytes": 900_000_000, "seeds": 250, "provider": "YTS", "info_hash": "b" * 40},
        ]),
    ]))
    page = MediaDetailPage(client)
    page.show_media(TorrentResult(title="The Matrix", uri="", media_type="movie", extra={"tmdb_id": 603}))
    assert wait_view(page, "streams")
    assert page.streams_table.isVisibleTo(page)
    assert not page.list_area.isVisibleTo(page)
    assert page.streams_table.rowCount() == 2
    played = []
    page.play_requested.connect(lambda s: played.append(s))
    page._on_stream_activated(0, 0)
    assert len(played) == 1 and played[0].title.startswith("Matrix.")


def test_streams_table_enqueue_stream(app):
    client = ElementumClient(session=FakeSession([matrix_streams_route()]))
    page = MediaDetailPage(client)
    page.show_media(TorrentResult(title="The Matrix", uri="", media_type="movie", extra={"tmdb_id": 603}))
    assert wait_view(page, "streams")
    enqueued = []
    page.enqueue_requested.connect(enqueued.append)
    page.enqueue_stream_at(0)
    assert len(enqueued) == 1
    assert enqueued[0].title.startswith("The.Matrix")


def test_raw_table_enqueue_row(app):
    from pitare.ui.search_tab import SearchTab

    routes = [
        ("/api/search", {"items": []}),
        ("/api/search/torrents", [
            {"uri": "magnet:?xt=urn:btih:" + "a" * 40, "name": "Zeta.1080p", "resolution": "1080p",
             "size_bytes": 100, "seeds": 5, "info_hash": "a" * 40},
        ]),
    ]
    client = ElementumClient(session=FakeSession(routes))
    tab = SearchTab(client)
    tab.current_query = "x"
    tab._on_search()
    assert wait_search(tab)
    assert tab.table.rowCount() == 1
    enqueued = []
    tab.enqueue_requested.connect(enqueued.append)
    tab.enqueue_row(0)
    assert len(enqueued) == 1 and enqueued[0].title == "Zeta.1080p"


def test_streams_table_sorts_seeds_numerically(app):
    """Le tri par seeds/taille doit etre numerique, pas lexicographique
    (sinon "97" > "864" en texte)."""
    client = ElementumClient(session=FakeSession([
        ndjson_route("M", [
            {"uri": "magnet:?xt=urn:btih:" + "a" * 40, "name": "S97", "resolution": "1080p",
             "size_bytes": 97, "seeds": 97, "provider": "P", "info_hash": "a" * 40},
            {"uri": "magnet:?xt=urn:btih:" + "b" * 40, "name": "S864", "resolution": "1080p",
             "size_bytes": 864, "seeds": 864, "provider": "P", "info_hash": "b" * 40},
            {"uri": "magnet:?xt=urn:btih:" + "c" * 40, "name": "S9", "resolution": "1080p",
             "size_bytes": 9, "seeds": 9, "provider": "P", "info_hash": "c" * 40},
        ]),
    ]))
    page = MediaDetailPage(client)
    page.show_media(TorrentResult(title="M", uri="", media_type="movie", extra={"tmdb_id": 603}))
    assert wait_view(page, "streams")
    page.streams_table.sortByColumn(3, Qt.SortOrder.DescendingOrder)  # seeds desc
    order = [page.streams_table.item(r, 0).text() for r in range(page.streams_table.rowCount())]
    assert order == ["S864", "S97", "S9"]
    page.streams_table.sortByColumn(2, Qt.SortOrder.DescendingOrder)  # taille desc
    order = [page.streams_table.item(r, 0).text() for r in range(page.streams_table.rowCount())]
    assert order == ["S864", "S97", "S9"]


def test_detail_streams_render_progressively(app):
    """Patch NDJSON : la table se peuple au fur et a mesure des providers (avant la fin)."""
    import threading

    gate = threading.Event()
    stream_a = {"uri": "magnet:?xt=urn:btih:" + "a" * 40, "name": "M.1080p.A",
                "resolution": "1080p", "seeds": 10, "info_hash": "a" * 40}
    stream_b = {"uri": "magnet:?xt=urn:btih:" + "b" * 40, "name": "M.1080p.B",
                "resolution": "1080p", "seeds": 20, "info_hash": "b" * 40}

    def gen():
        yield '{"type":"progress","done":1,"total":2,"waiting":["B"]}'
        yield '{"type":"streams","streams":[' + json.dumps(stream_a) + ']}'
        gate.wait(5)  # le 2e provider bloque : le 1er partiel doit deja etre affiche
        yield '{"type":"streams","streams":[' + json.dumps(stream_b) + ']}'
        yield '{"type":"results","streams":[' + json.dumps(stream_a) + "," + json.dumps(stream_b) + ']}'

    routes = [("/api/search/torrents", "M", gen())]
    client = ElementumClient(session=FakeSession(routes))
    page = MediaDetailPage(client)
    page.show_media(TorrentResult(title="M", uri="", media_type="movie", extra={"tmdb_id": 603}))
    deadline = time.monotonic() + 5
    while not page.streams and time.monotonic() < deadline:
        QTest.qWait(20)
    assert len(page.streams) == 1  # 1er partiel recu pendant que le worker tourne
    assert page.streams_table.rowCount() == 1  # table deja peuplee
    gate.set()
    assert wait_view(page, "streams")
    assert page.streams_table.rowCount() == 2


def test_page_back_at_root_emits_back_requested(app):
    client = ElementumClient(session=FakeSession([matrix_streams_route()]))
    page = MediaDetailPage(client)
    media = TorrentResult(title="The Matrix", uri="", media_type="movie", extra={"tmdb_id": 603})
    page.show_media(media)
    assert wait_view(page, "streams")
    fired = []
    page.back_requested.connect(lambda: fired.append(True))
    page.back()  # racine 'media' (header seul) non navigable : retour direct aux resultats
    assert fired == [True]


def test_page_back_button_depiles_internal_stack(app):
    routes = [
        ("/api/shows/1399", {
            "type": "show", "tmdb_id": 1399, "title": "Game of Thrones",
            "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 10}],
        }),
        ("/api/shows/1399/seasons/1", {
            "season_number": 1, "name": "Season 1",
            "episodes": [{"tmdb_id": 62085, "season_number": 1, "episode_number": 1, "name": "Winter Is Coming"}],
        }),
    ]
    client = ElementumClient(session=FakeSession(routes))
    page = MediaDetailPage(client)
    media = TorrentResult(title="Game of Thrones", uri="", media_type="show", extra={"tmdb_id": 1399})
    page.show_media(media)
    assert wait_view(page, "seasons")
    page.open_season(1)
    assert wait_view(page, "episodes")
    page.back()
    assert page.view == "seasons"
    # 'seasons' est la fille directe de la racine 'media' : retour direct aux resultats
    fired = []
    page.back_requested.connect(lambda: fired.append(True))
    page.back()
    assert fired == [True]


def test_search_tab_search_then_card_opens_detail_page(app):
    from pitare.ui.search_tab import SearchTab

    routes = [
        ("/api/search", {"items": [
            {"type": "movie", "tmdb_id": 603, "title": "The Matrix", "year": 1999, "rating": 8.7,
             "poster": "https://image.tmdb.org/t/p/w342/abc.jpg"},
        ]}),
        matrix_streams_route(),
    ]

    routes.insert(0, ("/api/search/torrents", []))
    client = ElementumClient(session=FakeSession(routes))
    tab = SearchTab(client)
    tab.current_query = "matrix"
    tab._on_search()
    assert tab._loading  # loader actif pendant la recherche
    assert wait_search(tab)
    assert not tab._loading
    assert len(tab.tmdb_results) == 1
    assert tab.grid.count() == 1  # section Films & séries : grille de cartes
    assert tab.sec_media.isVisibleTo(tab)
    assert not tab.sec_raw.isVisibleTo(tab)  # pas de torrent pour "matrix" (route vide)
    opened = []
    tab.open_media.connect(lambda r: opened.append(r))
    tab.grid.setCurrentRow(0)
    tab._on_open_media()
    assert len(opened) == 1  # la page detail appartient a MainWindow (signal open_media)
    assert opened[0].title == "The Matrix"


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
        ndjson_route("S01E01", [{
            "uri": "magnet:?xt=urn:btih:" + "b" * 40, "name": "GoT.S01E01.1080p",
            "resolution": "1080p", "info_hash": "b" * 40,
        }]),
    ]

    client = ElementumClient(session=FakeSession(routes))
    tab = CatalogueWidget(client)
    tab.ensure_loaded()  # chargement lazy à l'ouverture de l'onglet
    assert wait_catalogue(tab)  # chargement asynchrone
    assert len(tab.all_results) == 1
    assert tab.grid.count() == 1
    opened = []
    tab.open_media.connect(lambda r: opened.append(r))
    tab.grid.setCurrentRow(0)
    tab._on_open()
    assert len(opened) == 1 and opened[0].title == "The Matrix"
    # maintenant une serie : onglet Séries dédié (kind shows)
    routes.insert(0, ("/api/shows/lists/popular", {"items": [
        {"type": "show", "tmdb_id": 1399, "title": "Game of Thrones", "year": 2011},
    ]}))
    tab_series = CatalogueWidget(client, "shows")
    tab_series.ensure_loaded()
    assert wait_catalogue(tab_series)
    assert tab_series.grid.count() == 1
    tab_series.grid.setCurrentRow(0)
    opened.clear()
    tab_series.open_media.connect(lambda r: opened.append(r))
    tab_series._on_open()
    assert len(opened) == 1 and opened[0].title == "Game of Thrones"
    tab_series.stop()


def test_mini_player_time_and_position(app):
    from PySide6.QtWidgets import QLabel

    from pitare.ui.mini_player import MiniPlayer

    mini = MiniPlayer()
    mini.set_time(75, 2700)
    assert mini.findChild(QLabel, "timeCur").text() == "1:15"
    assert mini.findChild(QLabel, "timeDur").text() == "45:00"
    mini.set_time(0, 0)
    assert mini.findChild(QLabel, "timeCur").text() == "0:00"
    assert mini.findChild(QLabel, "timeDur").isHidden()  # duree inconnue : masque
    seeked = []
    mini.seeked.connect(lambda p: seeked.append(p))
    mini.set_position(0.5)
    assert mini.progress.value() == 500
    assert seeked == []  # pas de seek emis par la mise a jour de position


def test_main_window_builds_with_tabs(app):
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
        matrix_streams_route(),
    ]))
    window = MainWindow(load_settings(), client, Player("mpv"))
    window.settings.ask_subtitle_language = False  # pas de dialogue modal en test
    assert window.stack.count() == 8  # 7 vues nav + page detail (index 6) + onglet paramètres (index 7)
    assert window.stack.widget(0) is window.search_tab
    assert window.stack.widget(1) is window.films
    assert window.stack.widget(2) is window.series
    assert window.stack.widget(3) is window.anime_tab
    assert window.stack.widget(6) is window.detail_page
    assert window.stack.widget(7) is window.settings_view
    # recherche globale : top bar -> onglet recherche
    window._on_global_search("matrix")
    assert window.search_tab.current_query == "matrix"
    assert window.stack.currentIndex() == 0
    # open_media depuis un onglet -> page detail plein ecran, retour a l'onglet d'origine
    media = TorrentResult(title="The Matrix", uri="", media_type="movie", extra={"tmdb_id": 603})
    window.search_tab.open_media.emit(media)
    assert window.stack.currentIndex() == 6
    assert window._detail_return_row == 0
    window._on_detail_back()
    assert window.stack.currentIndex() == 0


def test_search_tab_torrents_section_lists_and_plays(app):
    from pitare.ui.search_tab import SearchTab

    routes = [
        ("/api/search", {"items": []}),
        ("/api/search/torrents", [{
            "uri": "magnet:?xt=urn:btih:" + "c" * 40, "name": "Big.Buck.Bunny.1080p",
            "resolution": "1080p", "size_bytes": 1_500_000_000, "seeds": 42,
            "provider": "YTS", "info_hash": "c" * 40,
        }]),
    ]
    client = ElementumClient(session=FakeSession(routes))
    tab = SearchTab(client)
    tab.current_query = "big buck bunny"
    tab._on_search()
    assert wait_search(tab)
    assert len(tab.results) == 1
    assert tab.table.rowCount() == 1  # section Torrents : table, pas de cards
    assert tab.sec_raw.isVisibleTo(tab)
    assert not tab.sec_media.isVisibleTo(tab)  # aucun média TMDB pour cette recherche
    played = []
    tab.play_requested.connect(lambda r: played.append(r))
    tab.table.setCurrentCell(0, 0)
    tab._on_open_raw()
    assert len(played) == 1
    assert played[0].uri.startswith("magnet:?xt=urn:btih:cccc")


def test_search_tab_torrents_section_sortable_and_paginated(app):
    from pitare.ui.search_tab import SearchTab, RAW_PAGE_SIZE

    routes = [
        ("/api/search", {"items": []}),
        ("/api/search/torrents", [
            {"uri": "magnet:?xt=urn:btih:" + "a" * 40, "name": "Zeta.1080p", "resolution": "1080p",
             "size_bytes": 100, "seeds": 5, "info_hash": "a" * 40},
            {"uri": "magnet:?xt=urn:btih:" + "b" * 40, "name": "Alpha.720p", "resolution": "720p",
             "size_bytes": 900, "seeds": 50, "info_hash": "b" * 40},
        ] + [
            {"uri": "magnet:?xt=urn:btih:" + chr(99 + i) * 40, "name": f"T{i:02d}", "resolution": "720p",
             "size_bytes": i, "seeds": i, "info_hash": chr(99 + i) * 40} for i in range(RAW_PAGE_SIZE)
        ]),
    ]
    client = ElementumClient(session=FakeSession(routes))
    tab = SearchTab(client)
    tab.current_query = "x"
    tab._on_search()
    assert wait_search(tab)
    assert tab.table.rowCount() == RAW_PAGE_SIZE  # page 1 paginee
    assert not tab.pager_widget.isHidden()
    tab._on_sort_header(3)  # Seeds, desc
    first = tab.table.item(0, 0).text()
    assert first == "Alpha.720p"  # 50 seeds > T49 (49)
    tab._on_sort_header(3)  # re-clic : asc
    assert tab.table.item(0, 0).text() == "T00"  # 0 seeds, plus petit
    tab._next_page()
    assert tab.page == 1
    assert tab.table.rowCount() == 2  # 2 resultats restants


def test_search_tab_cancel_stops_worker(app):
    import time as _time

    from pitare.ui.search_tab import SearchTab

    client = ElementumClient(session=FakeSession([("/api/search", {"items": []})]))
    orig = client.search

    def slow_search(query, media_type=None):
        _time.sleep(1)
        return orig(query, media_type)

    client.search = slow_search
    tab = SearchTab(client)
    tab.current_query = "lent"
    tab._on_search()
    assert tab._workers and any(w.isRunning() for w in tab._workers.values())
    assert tab.cancel_btn.isVisibleTo(tab)
    tab._on_cancel()
    assert tab._workers == {}  # les 3 sources (tmdb, anime, raw) sont annulees
    assert not tab._loading
    # recherche lancee via _on_search directement (pas run_search) : _searched=False
    # -> on revient sur l'écran d'accueil, pas sur l'empty box
    assert tab.home.isVisibleTo(tab)
    assert not tab.empty_box.isVisibleTo(tab)
    assert tab.empty_label.text()  # message d'annulation


def test_cancel_worker_thread_ends_cleanly(app):
    """Le worker annule termine son thread (pas de QThread detruit vivant a la sortie)."""
    import time as _time

    from pitare.ui.search_tab import SearchTab

    client = ElementumClient(session=FakeSession([("/api/search", {"items": []})]))

    def slow_search(query, media_type=None):
        _time.sleep(1)
        return []

    client.search = slow_search
    tab = SearchTab(client)
    tab.current_query = "lent"
    tab._on_search()
    tab._on_cancel()
    deadline = _time.monotonic() + 5
    while tab._graveyard and _time.monotonic() < deadline:
        QTest.qWait(50)
    for w in list(tab._graveyard):  # borné : le thread annulé DOIT finir (sinon abort au teardown)
        w.wait(2000)
    QTest.qWait(50)  # livraison du finished -> drop_from_graveyard
    assert tab._graveyard == []


def test_detail_header_renders_immediately_while_list_loads(app):
    """La fiche s'affiche tout de suite ; seule la zone liste est en chargement."""
    import time as _time

    client = ElementumClient(session=FakeSession([matrix_streams_route()]))
    orig = client.streams

    def slow_streams(*a, **k):
        _time.sleep(1)
        return orig(*a, **k)

    client.streams = slow_streams
    page = MediaDetailPage(client)
    media = TorrentResult(title="The Matrix", uri="", media_type="movie",
                          extra={"tmdb_id": 603, "year": 1999, "rating": 8.7, "overview": "Un film culte."})
    page.show_media(media)
    # immédiatement : header visible, liste en chargement
    assert page.view == "streams"  # la vue cible est atteinte des le debut du fetch
    assert page._list_state == "loading"
    assert page.title_label.text() == "The Matrix"
    assert page.loading_label.isVisibleTo(page)
    assert not page.streams_table.isVisibleTo(page)
    assert wait_view(page, "streams")
    assert page._list_state == "ready"
    assert page.streams_table.rowCount() == 1


def test_detail_seasons_rendered_as_rich_rows(app):
    """Saisons en lignes riches 64px avec widget, header media conserve."""
    routes = [
        ("/api/shows/1399", {
            "type": "show", "tmdb_id": 1399, "title": "Game of Thrones",
            "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 10}],
        }),
    ]
    client = ElementumClient(session=FakeSession(routes))
    page = MediaDetailPage(client)
    media = TorrentResult(title="Game of Thrones", uri="", media_type="show", extra={"tmdb_id": 1399})
    page.show_media(media)
    assert wait_view(page, "seasons")
    assert page.title_label.text() == "Game of Thrones"  # header media conservé
    assert page.list_area.count() == 1
    item = page.list_area.item(0)
    assert item.sizeHint().height() == 64
    assert page.list_area.itemWidget(item) is not None  # ligne riche


def test_detail_header_enriched_with_show_details(app):
    """La fiche serie affiche chips (genres, saisons, statut) et le casting."""
    routes = [
        ("/api/shows/1399", {
            "type": "show", "tmdb_id": 1399, "title": "Game of Thrones", "rating": 8.5, "year": 2011,
            "genres": ["Drama", "Fantastique"], "number_of_seasons": 8, "episode_runtime": 55,
            "status": "Termin\u00E9e", "overview": "Winter is coming.",
            "cast": [{"name": "Emilia Clarke"}, {"name": "Peter Dinklage"}],
            "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 10}],
        }),
    ]
    client = ElementumClient(session=FakeSession(routes))
    page = MediaDetailPage(client)
    media = TorrentResult(title="Game of Thrones", uri="", media_type="show", extra={"tmdb_id": 1399})
    page.show_media(media)
    assert wait_view(page, "seasons")
    chips = []
    for i in range(page.chips_row.count()):
        w = page.chips_row.itemAt(i).widget()
        if w is not None:
            chips.append(w.text())
    assert any("Drama" in c for c in chips)
    assert any("8 saisons" in c for c in chips)
    assert any("Termin\u00E9e" in c for c in chips)
    assert all("\u2605" not in c for c in chips)  # note retirée des chips (déjà dans meta)
    assert "\u2605 8.5" in page.meta_label.text()
    cast_chips = [page.cast_row.itemAt(i).widget() for i in range(page.cast_row.count())]
    cast_texts = [w.text() for w in cast_chips if w is not None]
    assert any("Emilia Clarke" in t for t in cast_texts)  # casting en badges
    assert page.overview_label.text() == "Winter is coming."


def test_detail_streams_table_keeps_relevance_order_and_loading_progress(app):
    """La table streams garde l'ordre de pertinence du client (colonne rang cachee)
    et affiche une progressbar pendant le chargement."""
    import time as _time

    client = ElementumClient(session=FakeSession([
        ndjson_route("The Matrix", [
            {"uri": "magnet:?xt=urn:btih:" + "a" * 40, "name": "ZZZ no match", "resolution": "1080p",
             "seeds": 999, "info_hash": "a" * 40},
            {"uri": "magnet:?xt=urn:btih:" + "b" * 40, "name": "Matrix.1999.1080p", "resolution": "1080p",
             "seeds": 1, "info_hash": "b" * 40},
        ]),
    ]))
    orig = client.streams_progressive

    def slow(*a, **k):
        _time.sleep(1)
        return orig(*a, **k)

    client.streams_progressive = slow
    page = MediaDetailPage(client)
    page.show_media(TorrentResult(title="The Matrix", uri="", media_type="movie", extra={"tmdb_id": 603}))
    # pendant le chargement : progressbar visible
    assert page._list_state == "loading"
    assert page.list_progress.isVisibleTo(page)
    assert wait_view(page, "streams")
    assert not page.list_progress.isVisibleTo(page)
    # ordre de pertinence conservé : Matrix d'abord malgré 1 seed, junk 999 seeds en dernier
    assert page.streams_table.item(0, 0).text().startswith("Matrix")
    assert page.streams_table.item(1, 0).text().startswith("ZZZ")
    assert page.streams_table.isColumnHidden(6)  # colonne rang cachee


def test_detail_streams_table_gets_vertical_space(app):
    """La table streams occupe la hauteur disponible (pas tassée à 2 lignes)."""
    client = ElementumClient(session=FakeSession([
        ndjson_route("The Matrix", [
            {"uri": "magnet:?xt=urn:btih:" + chr(97 + i) * 40, "name": f"Matrix.1999.1080p.part{i}",
             "resolution": "1080p", "seeds": i, "info_hash": chr(97 + i) * 40} for i in range(20)
        ]),
    ]))
    page = MediaDetailPage(client)
    page.resize(1360, 900)
    page.show()
    QTest.qWait(50)
    page.show_media(TorrentResult(title="The Matrix", uri="", media_type="movie", extra={"tmdb_id": 603}))
    assert wait_view(page, "streams")
    QTest.qWait(50)
    assert page.streams_table.rowCount() == 20
    assert page.streams_table.minimumHeight() >= 320
    assert page.streams_table.height() > 300  # la table a grandi, pas 2 lignes
    page.close()


def test_play_failure_does_not_auto_fallback(app, monkeypatch):
    """Un stream mort affiche l'erreur : PAS de repli automatique sur le stream suivant."""
    monkeypatch.setattr("pitare.ui.main_window.download_subtitle", lambda *a, **k: None)
    from pitare.config import load_settings
    from pitare.daemon.client import DaemonError
    from pitare.player import Player
    from pitare.ui.main_window import MainWindow

    client = ElementumClient(session=FakeSession([
        ("/api/system/info", {"version": "stub"}),
        ("/api/providers", []),
        ("/api/torrents", {"torrents": []}),
        ("/api/search", {"items": []}),
        ("/api/movies/lists/popular", {"items": []}),
        ("/api/playback/s1", {"id": "s1", "state": "ready", "buffer_progress": 100.0}),
    ]))

    def fake_play(uri, *a, **k):
        raise DaemonError("the torrent could not be played")

    client.play = fake_play
    window = MainWindow(load_settings(), client, Player("mpv"))
    window.settings.ask_subtitle_language = False
    window.player.play = lambda *a, **k: None
    QMessageBox = __import__("PySide6.QtWidgets", fromlist=["QMessageBox"]).QMessageBox
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    s1 = TorrentResult(title="Stream mort", uri="magnet:?xt=urn:btih:" + "deadbeef" * 5, extra={"tmdb_id": 1})
    s2 = TorrentResult(title="Stream ok", uri="magnet:?xt=urn:btih:" + "b" * 40, extra={"tmdb_id": 1})
    window.detail_page.streams = [s1, s2]
    window._play(s1)
    deadline = time.monotonic() + 5
    while window._play_worker is not None and time.monotonic() < deadline:
        w = window._play_worker
        if w.isRunning():
            w.wait(100)
        QTest.qWait(20)
    QTest.qWait(50)
    assert window.current is None  # aucun repli auto : current reste à None
    window._on_stop()


def test_play_failed_never_modal_in_offscreen(app):
    """Régression crash CI (Fatal Python error: Aborted) : _on_play_failed ne doit
    JAMAIS ouvrir de QMessageBox modale en QT_QPA_PLATFORM=offscreen, même via un
    signal de worker tardif. Aucun monkeypatch de QMessageBox ici : si une modale
    s'ouvrait, le process avorterait et la suite crasherait."""
    from pitare.config import load_settings
    from pitare.player import Player
    from pitare.ui.main_window import MainWindow

    client = ElementumClient(session=FakeSession([
        ("/api/system/info", {"version": "stub"}),
        ("/api/providers", []),
        ("/api/torrents", {"torrents": []}),
    ]))
    window = MainWindow(load_settings(), client, Player("mpv"))
    notified = []
    window.notify = lambda msg, kind="info": notified.append((msg, kind))
    window._on_play_failed("boom")  # ne doit pas avorter en offscreen
    assert notified and notified[0][1] == "error"
    window._on_stop()


def test_play_overlay_shows_live_stats(app):
    """L'overlay de lancement affiche buffer %, vitesse, peers, seeds en live."""
    from pitare.config import load_settings
    from pitare.player import Player
    from pitare.ui.main_window import MainWindow

    client = ElementumClient(session=FakeSession([
        ("/api/system/info", {"version": "stub"}),
        ("/api/providers", []),
        ("/api/torrents", {"torrents": []}),
        ("/api/search", {"items": []}),
        ("/api/movies/lists/popular", {"items": []}),
        ("/api/playback/s1", {"id": "s1", "state": "ready", "buffer_progress": 100.0}),
    ]))

    def fake_play(uri, *a, **k):
        cb = k.get("progress_cb")
        if cb:
            cb({"state": "buffering", "buffer_progress": 42.0, "download_rate": 3_145_728,
                "peers": 12, "seeds": 54})
        return {"id": "s1", "state": "ready", "stream_url": "http://127.0.0.1:65220/api/stream/s1/0"}

    client.play = fake_play
    window = MainWindow(load_settings(), client, Player("mpv"))
    window.settings.ask_subtitle_language = False  # pas de dialogue modal en test
    window.player.play = lambda *a, **k: None
    s = TorrentResult(title="Mon Film", uri="magnet:?xt=urn:btih:" + "b" * 40, extra={"tmdb_id": 1})
    window._play(s)
    assert window.busy_overlay.isVisibleTo(window)
    deadline = time.monotonic() + 5
    while window._play_worker is not None and time.monotonic() < deadline:
        w = window._play_worker
        if w.isRunning():
            w.wait(100)
        QTest.qWait(20)
    QTest.qWait(50)
    txt = window.busy_label.text()
    assert "42%" in txt and "Mo/s" in txt and "12 peers" in txt and "54 seeds" in txt, txt
    window._on_stop()


def test_search_unified_sections_per_source(app, monkeypatch, tmp_path):
    """Recherche unifiée : chaque section n'apparait que si sa source a des résultats."""
    import pitare.ui.search_tab as st
    from pitare.anime import AnimeEntry
    from pitare.ui.search_tab import SearchTab

    monkeypatch.setattr(st, "default_config_dir", lambda: tmp_path)  # cache TMDB du resolver
    monkeypatch.setattr(st, "search_anime", lambda *a, **k: [
        AnimeEntry(anilist_id=1, title="Naruto", cover="http://x/c.jpg"),
    ])
    routes = [
        ("/api/search", {"items": [
            {"type": "movie", "tmdb_id": 603, "title": "The Matrix", "year": 1999, "rating": 8.7},
        ]}),
        ("/api/search/torrents", [{
            "uri": "magnet:?xt=urn:btih:" + "d" * 40, "name": "Matrix.1080p.raw",
            "resolution": "1080p", "size_bytes": 100, "seeds": 7, "info_hash": "d" * 40,
        }]),
    ]
    client = ElementumClient(session=FakeSession(routes))
    tab = SearchTab(client)
    local = [TorrentResult(title="Matrix local", uri="magnet:?x=1", media_type="torrent", extra={"local": True})]
    tab.run_search("matrix", local=local)
    assert wait_search(tab)
    assert tab.sec_local.isVisibleTo(tab) and tab.local_grid.count() == 1
    assert tab.sec_media.isVisibleTo(tab) and tab.grid.count() == 1
    assert tab.sec_anime.isVisibleTo(tab) and tab.anime_grid.count() == 1
    assert tab.sec_raw.isVisibleTo(tab) and tab.table.rowCount() == 1
    assert tab.count_label.text()  # résumé multi-sources
    # carte média/anime -> open_media ; torrent/local -> lecture directe
    opened, played = [], []
    tab.open_media.connect(opened.append)
    tab.play_requested.connect(played.append)
    tab.grid.setCurrentRow(0)
    tab._on_open_media()
    tab.anime_grid.setCurrentRow(0)
    tab._on_open_anime()
    assert [r.title for r in opened] == ["The Matrix", "Naruto"]
    tab.table.setCurrentCell(0, 0)
    tab._on_open_raw()
    tab.local_grid.setCurrentRow(0)
    tab._on_open_local()
    assert len(played) == 2


def test_search_unified_hides_empty_sections(app):
    """Seule la section avec des résultats est visible (ici : torrents uniquement)."""
    from pitare.ui.search_tab import SearchTab

    routes = [
        ("/api/search", {"items": []}),
        ("/api/search/torrents", [{
            "uri": "magnet:?xt=urn:btih:" + "e" * 40, "name": "Solo.1080p",
            "resolution": "1080p", "seeds": 3, "info_hash": "e" * 40,
        }]),
    ]
    client = ElementumClient(session=FakeSession(routes))
    tab = SearchTab(client)
    tab.run_search("solo")
    assert wait_search(tab)
    assert tab.sec_raw.isVisibleTo(tab)
    assert not tab.sec_media.isVisibleTo(tab)
    assert not tab.sec_anime.isVisibleTo(tab)
    assert not tab.sec_local.isVisibleTo(tab)


def test_search_raw_partial_renders_progressively(app):
    """Les torrents apparaissent au fur et à mesure des providers (avant la fin)."""
    import threading

    from pitare.ui.search_tab import SearchTab

    gate = threading.Event()
    stream_a = {"uri": "magnet:?xt=urn:btih:" + "a" * 40, "name": "M.1080p.A",
                "resolution": "1080p", "seeds": 10, "info_hash": "a" * 40}

    def gen():
        yield '{"type":"progress","done":1,"total":2,"waiting":["B"]}'
        yield '{"type":"streams","streams":[' + json.dumps(stream_a) + ']}'
        gate.wait(5)  # le 2e provider bloque : le partiel doit deja etre affiche
        yield '{"type":"results","streams":[' + json.dumps(stream_a) + ']}'

    routes = [
        ("/api/search", {"items": []}),
        ("/api/search/torrents", "x", gen()),
    ]
    client = ElementumClient(session=FakeSession(routes))
    tab = SearchTab(client)
    tab.current_query = "x"
    tab._on_search()
    deadline = time.monotonic() + 5
    while not tab.results and time.monotonic() < deadline:
        QTest.qWait(20)
    assert len(tab.results) == 1  # partiel reçu pendant que le worker tourne
    assert tab.sec_raw.isVisibleTo(tab) and tab.table.rowCount() == 1
    gate.set()
    assert wait_search(tab)
    assert tab.table.rowCount() == 1


def test_direct_search_clears_stale_local_section(app, tmp_path, monkeypatch):
    """Apres une recherche globale (entrées locales), une recherche tapee dans
    l'onglet ne doit plus afficher l'ancienne section 'Ma bibliothèque'."""
    import pitare.ui.search_tab as st
    from pitare.ui.search_tab import SearchTab

    monkeypatch.setattr(st, "default_config_dir", lambda: tmp_path)
    monkeypatch.setattr(st, "search_anime", lambda *a, **k: [])
    routes = [
        ("/api/search", {"items": []}),
        ("/api/search/torrents", []),
    ]
    client = ElementumClient(session=FakeSession(routes))
    tab = SearchTab(client)
    local = [TorrentResult(title="Film Local", uri="magnet:?x=1", media_type="torrent", extra={"local": True})]
    tab.run_search("film", local=local)
    assert wait_search(tab)
    assert tab.sec_local.isVisibleTo(tab)  # section locale affichee
    # nouvelle recherche directement dans l'onglet : la section locale doit disparaitre
    tab.current_query = "autre chose"
    tab._on_search()
    assert wait_search(tab)
    assert tab._local_results == []
    assert not tab.sec_local.isVisibleTo(tab)


def test_new_search_replaces_loading_one(app):
    """Lancer une recherche pendant un chargement en cours annule la precedente."""
    import time as _time

    from pitare.ui.search_tab import SearchTab

    client = ElementumClient(session=FakeSession([("/api/search", {"items": []})]))

    def slow_search(query, media_type=None):
        _time.sleep(1)
        return []

    client.search = slow_search
    tab = SearchTab(client)
    tab.current_query = "lent"
    tab._on_search()
    assert tab._loading
    tab.current_query = "rapide"
    tab._on_search()  # remplace la recherche en cours au lieu d'etre ignoree
    assert wait_search(tab)
    assert tab.current_query == "rapide"
    assert not tab._loading


def test_stop_keeps_worker_reference_until_thread_ends(app):
    """stop() ne laisse pas un QThread running sans reference (abort Qt au teardown)."""
    import time as _time

    from pitare.ui.search_tab import SearchTab

    client = ElementumClient(session=FakeSession([("/api/search", {"items": []})]))

    def slow_search(query, media_type=None):
        _time.sleep(1)
        return []

    client.search = slow_search
    tab = SearchTab(client)
    tab.current_query = "lent"
    tab._on_search()
    tab.stop()
    assert tab._workers == {}
    deadline = _time.monotonic() + 5
    while tab._graveyard and _time.monotonic() < deadline:
        QTest.qWait(50)
    for w in list(tab._graveyard):  # borné : le thread annulé DOIT finir (sinon abort au teardown)
        w.wait(2000)
    QTest.qWait(50)  # livraison du finished -> drop_from_graveyard
    assert tab._graveyard == []  # le worker annule a bien termine son thread


def test_all_card_grids_have_dragdrop_disabled(app, tmp_path, monkeypatch):
    """Un clic-glisse sur une carte ne doit jamais la deplacer (NoDragDrop partout)."""
    from PySide6.QtWidgets import QListWidget

    import pitare.ui.search_tab as st
    from pitare.ui.anime_tab import AnimeTab
    from pitare.ui.catalogue import CatalogueWidget
    from pitare.ui.media_detail_page import MediaDetailPage
    from pitare.ui.search_tab import SearchTab

    monkeypatch.setattr(st, "default_config_dir", lambda: tmp_path)
    client = ElementumClient(session=FakeSession([("/api/search", {"items": []})]))
    no_drag = QListWidget.DragDropMode.NoDragDrop
    tab = SearchTab(client)
    for g in (tab.local_grid, tab.grid, tab.anime_grid):
        assert g.dragDropMode() == no_drag
    cat = CatalogueWidget(client, "movies")
    assert cat.grid.dragDropMode() == no_drag
    an = AnimeTab(client, cache_dir=tmp_path / "anime")
    assert an.grid.dragDropMode() == no_drag
    page = MediaDetailPage(client)
    assert page.list_area.dragDropMode() == no_drag
    cat.stop()
    an.stop()



def test_resume_percent_ignored_when_watched(tmp_path):
    """progress=1.0 (épisode vu) -> None (pas de --start=100%, player sur la dernière frame)."""
    from pitare.library import Library
    from pitare.ui.main_window import resume_percent

    lib = Library(tmp_path / "lib.json")
    uri = "magnet:?xt=urn:btih:" + "c" * 40
    lib.record_play(uri, "Ep", 1.0)
    assert resume_percent(lib, uri) is None  # 100% ignoré -> lecture depuis le début
    lib.record_play(uri, "Ep", 0.42)
    assert resume_percent(lib, uri) == 42.0  # en cours -> reprise
    lib.record_play(uri, "Ep", 0.0)
    assert resume_percent(lib, uri) is None  # jamais vu

def _make_main_window():
    """MainWindow offscreen avec daemon stubbe (routes minimales)."""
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
        matrix_streams_route(),
    ]))
    window = MainWindow(load_settings(), client, Player("mpv"))
    window.settings.ask_subtitle_language = False  # pas de dialogue modal en test
    return window


def _close_window(window):
    window._stop_play_workers()
    window.close()
    window.deleteLater()
    QTest.qWait(50)


def test_search_and_daemon_live_in_sidebar_not_topbar(app):
    """Refonte sidebar 2026-12-13 : plus de topbar ; recherche et pastille daemon
    sont dans la sidebar, le header de page reste dans le content_side."""
    from PySide6.QtWidgets import QLabel, QWidget

    window = _make_main_window()
    assert window.findChild(QWidget, "topBar") is None      # topbar supprimée
    assert window.findChildren(QLabel, "logo") == []      # plus de doublon de brand
    assert window.search_btn.parent() is window.sidebar
    assert window.daemon_label.parent() is window.sidebar
    title = window.findChild(QLabel, "pageTitle")
    assert title is not None
    assert title.parent() is window.content_side  # header du widget droit du splitter
    _close_window(window)


def test_on_section_updates_content_header(app):
    """Le header de contenu affiche le titre de la section courante (ex. Films)."""
    from PySide6.QtWidgets import QWidget

    from pitare.i18n import tr

    window = _make_main_window()
    window._on_section(1)  # Films
    assert window.stack.currentIndex() == 1
    assert window.page_title.isVisibleTo(window)
    assert window.page_title.text() == tr("nav.films")
    assert window.page_title.parent() is window.content_side  # header hors sidebar
    window._on_section(0)  # retour Recherche
    assert window.page_title.isVisibleTo(window)
    assert window.page_title.text() == tr("nav.search")
    _close_window(window)


def test_detail_page_hides_content_header(app):
    """Page detail plein ecran (stack index 6) : header masque ; retour -> visible."""
    from pitare.i18n import tr

    window = _make_main_window()
    window._on_section(1)
    assert window.page_title.isVisibleTo(window)
    window._switch_stack(6)  # page detail plein ecran
    assert window.stack.currentIndex() == 6
    assert window.page_title.isHidden()
    assert not window.page_title.isVisibleTo(window)
    window._switch_stack(0)  # retour a la vue d'origine
    assert window.stack.currentIndex() == 0
    assert window.page_title.isVisibleTo(window)
    assert window.page_title.text() == tr("nav.search")
    _close_window(window)


def test_page_header_x_aligns_with_page_content(app):
    """u14 : alignement optique — le header de page a le même x que le contenu des pages
    (marge de page de 12 px), mesuré aussi sur le premier item de la grille recherche."""
    from PySide6.QtCore import QPoint, QSize
    from PySide6.QtWidgets import QListWidgetItem

    from pitare.ui.thumbnails import CARD_SIZE

    window = _make_main_window()
    window.resize(1280, 720)
    window.show()
    QTest.qWait(50)
    grid = window.search_tab.grid
    item = QListWidgetItem()
    item.setSizeHint(CARD_SIZE + QSize(4, 4))
    grid.addItem(item)
    QTest.qWait(50)
    # x du header vs x de la colonne de contenu, en coordonnées du content_side (niveau layout)
    header_x = window.content_layout.contentsMargins().left() + window.page_header_row.contentsMargins().left()
    content_x = window.content_layout.contentsMargins().left() + window.search_tab.layout().contentsMargins().left()
    assert abs(header_x - content_x) <= 1, f"header x={header_x} != contenu x={content_x}"
    # le premier item de la grille n'est pas à gauche du header (niveau pixel)
    hdr_abs = window.page_title.mapTo(window.content_side, QPoint(0, 0)).x()
    item_abs = grid.viewport().mapTo(window.content_side, grid.visualItemRect(item).topLeft()).x()
    assert item_abs >= hdr_abs, f"carte x={item_abs} < header x={hdr_abs}"
    _close_window(window)


def test_propagate_theme_normalizes_to_dark(app):
    """Thème clair supprimé (2026-12-13) : _propagate_theme normalise toute valeur en "dark".
    (u12 : _propagate_theme recompose les icônes des cartes existantes.)"""
    import hashlib

    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QListWidgetItem

    from pitare.ui.thumbnails import CARD_SIZE, compose_card, placeholder_pixmap

    def icon_hash(item):
        img = item.icon().pixmap(CARD_SIZE).toImage()
        h = hashlib.sha256()
        for y in range(0, img.height(), 17):
            for x in range(0, img.width(), 17):
                c = img.pixelColor(x, y)
                h.update(bytes((c.red(), c.green(), c.blue(), c.alpha())))
        return h.hexdigest()

    window = _make_main_window()
    tab = window.search_tab
    r = TorrentResult(title="The Matrix", uri="", media_type="movie", extra={"tmdb_id": 603, "year": 1999})
    item = QListWidgetItem()
    item.setSizeHint(CARD_SIZE + QSize(4, 4))
    item.setData(Qt.ItemDataRole.UserRole, r)
    tab.grid.addItem(item)
    tab._thumb_items[r.title] = item
    item.setIcon(compose_card(placeholder_pixmap(r.title, theme="dark"), r.title, "", year="1999", theme="dark"))
    dark_hash = icon_hash(item)
    window._propagate_theme("light")  # thème clair supprimé (2026-12-13) : normalisé en "dark"
    assert tab._theme == "dark"
    # un seul thème existe : la carte recomposée reste identique
    assert icon_hash(item) == dark_hash, "recomposition dark devrait produire la même carte"
    _close_window(window)

def test_main_window_paints_gradient_background_with_alpha(app):
    """Fond fenêtre en DÉGRADÉ vertical (win_grad_top teinté accent -> win_grad_bottom
    quasi-noir), peint sur TOUTE la rect avec alpha >= 1 (jamais 0 : anti click-through
    DWM des fenêtres WS_EX_LAYERED). Hors Mica (offscreen) : alpha 255 attendu."""
    from PySide6.QtGui import QImage
    from PySide6.QtTest import QTest

    window = _make_main_window()
    window.resize(800, 600)
    window.show()
    QTest.qWait(50)
    img = window.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    min_a = min(img.pixelColor(x, y).alpha()
                for x in range(0, img.width(), 7) for y in range(0, img.height(), 7))
    assert min_a >= 1, f"alpha min={min_a} (0 = click-through)"
    # dégradé vertical : haut teinté accent != bas quasi-noir, et horizontalement uni
    top = img.pixelColor(img.width() // 2, 3)
    bottom = img.pixelColor(img.width() // 2, img.height() - 3)
    assert (top.red(), top.green(), top.blue()) != (bottom.red(), bottom.green(), bottom.blue()), \
        "pas de dégradé vertical visible dans le fond fenêtre"
    left = img.pixelColor(3, 3)
    right = img.pixelColor(img.width() - 3, 3)
    assert abs(left.red() - right.red()) <= 2 and abs(left.blue() - right.blue()) <= 2, \
        "le dégradé devrait être vertical (haut/bas), pas horizontal"
    _close_window(window)

