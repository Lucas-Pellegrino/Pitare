"""Tests offscreen des boutons favori/suivi de la fiche média (MediaDetailPage)."""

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
    def show(self, tmdb_id):
        return {"seasons": [{"season_number": 1, "episode_count": 3}]}

    def streams_progressive(self, tmdb_id, kind, title="", progress_cb=None, streams_cb=None):
        return []

    def streams(self, tmdb_id, kind, season=None, episode=None, title=""):
        return []


def _movie_result():
    return TorrentResult(title="Fight Club", uri="magnet:f", media_type="movie",
                         extra={"tmdb_id": 550})


def test_favorite_button_emits_and_reflects_state(app, tmp_path):
    lib = Library(tmp_path / "lib.json")
    page = MediaDetailPage(client=StubClient())
    page.library = lib
    toggles = []
    page.favorite_toggled.connect(toggles.append)
    page.show_media(_movie_result())
    assert not page.fav_btn.isChecked()
    QTest.mouseClick(page.fav_btn, Qt.MouseButton.LeftButton)
    assert len(toggles) == 1 and toggles[0].extra["tmdb_id"] == 550
    # l'état coché reflète la librairie au ré-affichage de la fiche
    lib.set_favorite("tmdb:movie:550", True, title="Fight Club", kind="movie", tmdb_id=550)
    page.show_media(_movie_result())
    assert page.fav_btn.isChecked()
    assert not page.track_btn.isChecked()
    page.close()
    page.deleteLater()


def test_tracking_button_emits(app, tmp_path):
    lib = Library(tmp_path / "lib.json")
    page = MediaDetailPage(client=StubClient())
    page.library = lib
    toggles = []
    page.tracking_toggled.connect(toggles.append)
    page.show_media(_movie_result())
    QTest.mouseClick(page.track_btn, Qt.MouseButton.LeftButton)
    assert len(toggles) == 1
    lib.set_tracking("tmdb:movie:550", True, title="Fight Club", kind="movie", tmdb_id=550)
    page.show_media(_movie_result())
    assert page.track_btn.isChecked()
    page.close()
    page.deleteLater()


def test_no_library_no_crash(app, tmp_path):
    page = MediaDetailPage(client=StubClient())
    page.show_media(_movie_result())  # library=None : boutons désactivés, pas de crash
    assert not page.fav_btn.isEnabled()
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
