"""Tests offscreen du bouton unique « bibliothèque » de la fiche média (MediaDetailPage)."""

import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import TorrentResult
from pitare.library import Library
from pitare.ui.media_detail_page import MediaDetailPage


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


class StubClient:
    def __init__(self):
        self.lib_calls = []

    def show(self, tmdb_id, lang=None):
        return {"seasons": [{"season_number": 1, "episode_count": 3}]}

    def streams_progressive(self, tmdb_id, kind, title="", progress_cb=None, streams_cb=None):
        return []

    def movie(self, tmdb_id):
        return {"tmdb_id": tmdb_id, "title": "Fight Club", "runtime": 139}

    def streams(self, tmdb_id, kind, season=None, episode=None, title=""):
        return []

    def library_add(self, kind, tmdb_id):
        self.lib_calls.append(("add", kind, tmdb_id))

    def library_remove(self, kind, tmdb_id):
        self.lib_calls.append(("remove", kind, tmdb_id))

    def season(self, tmdb_id, n):
        return {"season_number": n,
                "episodes": [{"episode_number": i, "name": f"Ep {i}", "air_date": ""} for i in range(1, 4)]}


def _movie_result(**extra):
    base = {"tmdb_id": 550}
    base.update(extra)
    return TorrentResult(title="Fight Club", uri="magnet:f", media_type="movie", extra=base)


def _wait_workers(page, timeout=5.0):
    import time
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        busy = (page._worker is not None and page._worker.isRunning()) or \
               (getattr(page, "_detail_worker", None) is not None and page._detail_worker.isRunning())
        if not busy:
            break
        QTest.qWait(30)
    QTest.qWait(60)


def test_single_library_button_toggles_daemon(app, tmp_path):
    """Un seul bouton lib_btn : clic -> POST daemon + cache, re-clic -> DELETE daemon."""
    from pitare.daemon.library_cache import DaemonLibraryCache
    client = StubClient()
    cache = DaemonLibraryCache(tmp_path / "lib_daemon.json")
    page = MediaDetailPage(client=client)
    page.lib_cache = cache
    page.show_media(_movie_result())
    _wait_workers(page)
    assert page.lib_btn.isEnabled()
    assert not page.lib_btn.isChecked()
    page.lib_btn.click()  # -> ajout
    _wait_workers(page)
    assert ("add", "movies", 550) in client.lib_calls
    assert page._stack[0][1].extra.get("in_library") is True
    assert page.lib_btn.isChecked()
    assert cache.is_in("movies", 550)
    page.lib_btn.click()  # -> retrait
    _wait_workers(page)
    assert ("remove", "movies", 550) in client.lib_calls
    assert page._stack[0][1].extra.get("in_library") is False
    assert not page.lib_btn.isChecked()
    assert not cache.is_in("movies", 550)
    page.close()
    page.deleteLater()


def test_library_button_reflects_in_library_from_daemon(app, tmp_path):
    """extra.in_library renvoyé par le daemon -> bouton coché + badge hero."""
    from pitare.i18n import tr
    page = MediaDetailPage(client=StubClient())
    page.show_media(_movie_result(in_library=True))
    _wait_workers(page)
    assert page.lib_btn.isChecked()
    assert page.lib_btn.toolTip() == tr("detail.remove_from_library")
    assert page.hero.lib_badge.isVisibleTo(page)
    assert page.hero.lib_badge.text() == tr("detail.in_library")
    page.close()
    page.deleteLater()


def test_library_button_works_without_local_library(app, tmp_path):
    """Le bouton bibliothèque ne dépend plus du stockage local : actif dès qu'un tmdb_id existe."""
    page = MediaDetailPage(client=StubClient())
    page.show_media(_movie_result())  # library=None : pas de crash, bouton actif
    _wait_workers(page)
    assert page.lib_btn.isEnabled()
    page.close()
    page.deleteLater()


def test_library_button_disabled_without_tmdb(app, tmp_path):
    """Torrent brut sans tmdb_id : bouton grisé + tooltip explicatif (daemon stocke par tmdb_id)."""
    from pitare.i18n import tr
    page = MediaDetailPage(client=StubClient())
    raw = TorrentResult(title="Torrent brut", uri="magnet:?xt=urn:btih:raw", media_type="torrent", extra={})
    page.show_media(raw)
    _wait_workers(page)
    assert not page.lib_btn.isEnabled()
    assert page.lib_btn.toolTip() == tr("detail.library_needs_tmdb")
    page.close()
    page.deleteLater()


def test_episode_watched_badge_on_tmdb_fiche_without_uri(app, tmp_path):
    """Constat #16 : fiche TMDB pure (uri="") avec tmdb_id -> les badges « vu »
    locaux s'appliquent quand même (avant : condition sur media.uri -> rien)."""
    from pitare.i18n import tr

    lib = Library(tmp_path / "lib.json")
    lib.mark_episode_watched("tmdb:tv:101", 1, 1)
    page = MediaDetailPage(client=StubClient())
    page.library = lib
    media = TorrentResult(title="Serie", uri="", media_type="show", extra={"tmdb_id": 101})
    page.show_media(media)
    page.open_season(1)
    import time
    from PySide6.QtTest import QTest
    deadline = time.monotonic() + 5
    while page._list_state != "ready" and time.monotonic() < deadline:
        QTest.qWait(30)

    assert page.list_area.count() == 3
    row0 = page.list_area.itemWidget(page.list_area.item(0))
    assert tr("episode.badge.watched") in row0.meta_label.text()
    row1 = page.list_area.itemWidget(page.list_area.item(1))
    assert tr("episode.badge.watched") not in (row1.meta_label.text() if hasattr(row1, "meta_label") else "")
    page._stop_worker()
    page.loader.stop()
    page.close()
    page.deleteLater()


def test_header_kind_and_status_translated(app, tmp_path):
    """A3/A5 : la fiche n'affiche plus 'movie'/'show'/'RELEASING' en brut."""
    page = MediaDetailPage(client=StubClient())
    page._populate_header({"media_type": "movie", "rating": 8.4, "year": 1999, "status": "RELEASED"})
    meta = page.meta_label.text()
    assert "movie" not in meta and "Film" in meta
    chips = [page.chips_row.itemAt(i).widget().text() for i in range(page.chips_row.count()) if page.chips_row.itemAt(i).widget()]
    assert any("Terminé" in c or "En cours" in c for c in chips), chips
    assert not any("RELEASED" in c for c in chips)

    page.deleteLater()


def test_header_show_kind_translated(app):
    page = MediaDetailPage(client=StubClient())
    page._populate_header({"media_type": "show", "number_of_seasons": 2})
    assert "Série" in page.meta_label.text()
    page.deleteLater()


def _show_episodes(page, lib, tmdb_id=1399):
    """Affiche la vue épisodes d'une série (saison 1, 3 épisodes)."""
    from pitare.daemon.client import ElementumClient  # noqa
    page._stack = [("media", TorrentResult(title="GoT", uri="magnet:got", media_type="tv", extra={"tmdb_id": tmdb_id}))]
    page._stack.append(("episodes", {"season_number": 1, "episodes": [
        {"episode_number": 1, "name": "E1", "overview": "", "air_date": "2011-04-17"},
        {"episode_number": 2, "name": "E2", "overview": "", "air_date": "2011-04-24"},
        {"episode_number": 3, "name": "E3", "overview": "", "air_date": "2011-05-01"},
    ]}))
    page._set_view("episodes")


def test_episode_watched_badge(app, tmp_path):
    from pitare.ui.rows import RowWidget

    lib = Library(tmp_path / "lib.json")
    lib.mark_episode_watched("tmdb:tv:1399", 1, 2)
    page = MediaDetailPage(client=StubClient())
    page.library = lib
    _show_episodes(page, lib)
    metas = []
    for i in range(page.list_area.count()):
        w = page.list_area.itemWidget(page.list_area.item(i))
        metas.append(w.meta_label.text() if isinstance(w, RowWidget) else "")
    assert "vu" in metas[1] and "vu" not in metas[0] and "vu" not in metas[2]
    page.close()
    page.deleteLater()


def test_mark_episode_via_context_menu_helper(app, tmp_path):
    """_mark_episode bascule l'état vu et re-render la liste (badge)."""
    lib = Library(tmp_path / "lib.json")
    page = MediaDetailPage(client=StubClient())
    page.library = lib
    _show_episodes(page, lib)
    assert not lib.is_episode_watched("tmdb:tv:1399", 1, 1)
    page._mark_episode("tmdb:tv:1399", 1, 1, True)
    assert lib.is_episode_watched("tmdb:tv:1399", 1, 1)
    page._mark_episode("tmdb:tv:1399", 1, 1, False)
    assert not lib.is_episode_watched("tmdb:tv:1399", 1, 1)
    page.close()
    page.deleteLater()


def test_hero_banner_height_and_backdrop(app):
    """Le hero fait 340px, peint le backdrop + scrim sombre (texte blanc lisible)."""
    from PySide6.QtGui import QPixmap
    from PySide6.QtCore import Qt as _Qt

    from pitare.ui.hero_banner import HeroBanner, HERO_HEIGHT

    assert HERO_HEIGHT == 340
    hero = HeroBanner()
    hero.resize(1200, HERO_HEIGHT)
    hero.show()
    assert hero.height() == 340
    pix = QPixmap(400, 225)
    pix.fill(_Qt.GlobalColor.red)
    hero.set_backdrop(pix)
    QTest.qWait(30)
    img = hero.grab().toImage()
    # le scrim en bas est sombre (lisibilité du texte blanc) même avec un backdrop rouge
    bottom = img.pixelColor(600, HERO_HEIGHT - 6)
    assert bottom.red() < 80 and bottom.green() < 80 and bottom.blue() < 80
    hero.close()


def test_detail_page_uses_hero(app, tmp_path):
    """La fiche détail a un hero (hauteur MINIMALE 340 px, il grandit avec le synopsis)
    avec les boutons d'action dedans."""
    lib = Library(tmp_path / "lib.json")
    page = MediaDetailPage(client=StubClient())
    page.library = lib
    page.show_media(_movie_result())
    assert page.hero.height() >= 340  # min 340, grandit si le contenu dépasse (synopsis non tronqué)
    assert page.hero.isAncestorOf(page.back_btn)
    assert page.hero.isAncestorOf(page.lib_btn)
    page.close()
    page.deleteLater()


def test_streams_quality_chips_filter(app, tmp_path):
    """Les chips de la fiche filtrent la table des streams (qualité, seeders)."""
    from pitare.daemon.client import TorrentResult

    lib = Library(tmp_path / "lib.json")
    page = MediaDetailPage(client=StubClient())
    page.library = lib
    page.streams = [
        TorrentResult(title="4K", uri="magnet:4k", media_type="movie", quality="2160p", seeders=100),
        TorrentResult(title="1080p low seeds", uri="magnet:1080", media_type="movie", quality="1080p", seeders=2),
        TorrentResult(title="720p", uri="magnet:720", media_type="movie", quality="720p", seeders=50),
    ]
    page._render_streams_table()
    assert page.streams_table.rowCount() == 3
    page._set_quality_filter("1080p")
    assert page.streams_table.rowCount() == 1
    page._set_quality_filter("4k")
    assert page.streams_table.rowCount() == 1  # 2160p matche 4K
    page._set_quality_filter("")
    page.seeds_chip.setChecked(True)
    page._render_streams_table()
    assert page.streams_table.rowCount() == 2  # seeders >= 10 uniquement
    page.close()
    page.deleteLater()


def test_hero_lib_badge_hidden_when_not_in_library(app, tmp_path):
    """Le badge 'dans ma bibliothèque' n'apparaît que si le daemon dit in_library."""
    from pitare.i18n import tr
    page = MediaDetailPage(client=StubClient())
    page.show_media(_movie_result())  # pas de in_library
    _wait_workers(page)
    assert not page.hero.lib_badge.isVisibleTo(page)
    page.show_media(_movie_result(in_library=True))
    _wait_workers(page)
    assert page.hero.lib_badge.isVisibleTo(page)
    assert page.hero.lib_badge.text() == tr("detail.in_library")
    page.close()
    page.deleteLater()


def test_breadcrumb_shows_current_episode(app, tmp_path):
    """En vue streams d'une série, le breadcrumb indique l'épisode ouvert (SxxEyy)."""
    page = MediaDetailPage(client=StubClient())
    page.library = Library(tmp_path / "lib.json")
    show = TorrentResult(title="Serie demo", uri="magnet:s", media_type="show",
                         extra={"tmdb_id": 1})
    page._stack = [
        ("media", show),
        ("seasons", {"seasons": [{"season_number": 2, "episode_count": 12}]}),
        ("episodes", {"season_number": 2, "name": "Season 2", "episodes": []}),
        ("streams", []),
    ]
    page.current_episode = (2, 5)
    page._set_view("streams")
    assert "S02E05" in page.breadcrumb.text()
    # sans épisode courant (film) : pas de SxxEyy
    page.current_episode = None
    page._set_view("streams")
    assert "S02E05" not in page.breadcrumb.text()
    page.close()
    page.deleteLater()


def test_streams_table_episode_column(app, tmp_path):
    """Colonne Épisode : visible seulement pour un épisode, SxxEyy exact en gras,
    pack sans marqueur en « — » ; cachée pour un film."""
    from pitare.daemon.client import TorrentResult
    page = MediaDetailPage(client=StubClient())
    page.library = Library(tmp_path / "lib.json")
    page.current_episode = (1, 2)
    page._view = "streams"
    page.streams = [
        TorrentResult(title="Serie demo S01E02 1080p", uri="magnet:a", seeders=5),
        TorrentResult(title="Serie demo Saison 1 complete", uri="magnet:b", seeders=3),
    ]
    page._render_streams_table()
    assert not page.streams_table.isColumnHidden(1)
    assert page.streams_table.item(0, 1).text() == "S01E02"
    assert page.streams_table.item(0, 1).font().bold()
    assert page.streams_table.item(1, 1).text() == "—"
    # film : colonne cachée
    page.current_episode = None
    page._render_streams_table()
    assert page.streams_table.isColumnHidden(1)
    page.close()
    page.deleteLater()


def test_play_stream_carries_episode_context(app, tmp_path):
    """Le stream émis en play_requested contient season/episode/series_title :
    sert au choix du fichier par le daemon et à la recherche de sous-titres SxxEyy."""
    page = MediaDetailPage(client=StubClient())
    page.library = Library(tmp_path / "lib.json")
    show = TorrentResult(title="Serie demo", uri="magnet:s", media_type="show", extra={"tmdb_id": 1})
    page._stack = [("media", show), ("streams", [])]
    page.current_episode = (2, 5)
    page._view = "streams"
    stream = TorrentResult(title="Serie demo S02E05 1080p", uri="magnet:x", seeders=3)
    played = []
    page.play_requested.connect(played.append)
    # simule l'activation via le helper + émission (comme _on_stream_activated)
    page.play_requested.emit(page._with_episode_context(stream))
    assert played and played[0].extra["season"] == 2 and played[0].extra["episode"] == 5
    assert played[0].extra["series_title"] == "Serie demo"
    page.close()
    page.deleteLater()
