"""Tests offscreen de la fiche media enrichie : fiche film /api/movies/{id},
tagline, bande-annonce YouTube, cast cliquable (signal person_requested)."""

import os
import time

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import TorrentResult
from pitare.ui.media_detail_page import MediaDetailPage


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


MOVIE_DETAIL = {
    "tmdb_id": 550, "title": "Fight Club", "runtime": 139, "tagline": "Mischief. Mayhem. Soap.",
    "release_date": "1999-10-15",
    "cast": [{"tmdb_id": 819, "name": "Edward Norton", "character": "The Narrator", "profile": None}],
    "videos": [{"name": "Official Trailer", "site": "YouTube", "key": "vKQi3bBA1y8", "type": "Trailer", "language": "en"}],
}


class StubClient:
    def __init__(self):
        self.movie_calls = []

    def show(self, tmdb_id):
        return {"seasons": []}

    def movie(self, tmdb_id):
        self.movie_calls.append(tmdb_id)
        return dict(MOVIE_DETAIL)

    def streams_progressive(self, tmdb_id, kind, title="", progress_cb=None, streams_cb=None):
        return []

    def streams(self, *a, **k):
        return []


def _wait_workers(page, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        busy = (page._worker is not None and page._worker.isRunning()) or                (getattr(page, "_detail_worker", None) is not None and page._detail_worker.isRunning())
        if not busy:
            break
        QTest.qWait(30)
    QTest.qWait(60)


def _movie_result():
    return TorrentResult(title="Fight Club", uri="magnet:f", media_type="movie",
                         extra={"tmdb_id": 550, "poster": None, "backdrop": None})


def test_movie_detail_fetches_and_enriches_header(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    client = StubClient()
    page = MediaDetailPage(client=client)
    page.show_media(_movie_result())
    _wait_workers(page)
    assert client.movie_calls == [550]
    media = page._stack[0][1]
    assert media.extra.get("runtime") == 139
    assert media.extra.get("tagline") == "Mischief. Mayhem. Soap."
    assert page.tagline_label.text() == "Mischief. Mayhem. Soap."
    assert not page.trailer_btn.isHidden()
    page.close()
    page.deleteLater()


def test_cast_link_emits_person_requested(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    got = []
    page.person_requested.connect(got.append)
    page.show_media(_movie_result())
    _wait_workers(page)
    assert "person:819" in page.cast_label.text()
    page.cast_label.linkActivated.emit("person:819")
    assert got == [819]
    page.close()
    page.deleteLater()


def test_trailer_button_opens_youtube(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    from PySide6.QtGui import QDesktopServices
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    page = MediaDetailPage(client=StubClient())
    page.show_media(_movie_result())
    _wait_workers(page)
    page.trailer_btn.click()
    assert opened and "youtube.com/watch?v=vKQi3bBA1y8" in opened[0]
    page.close()
    page.deleteLater()


def test_no_detail_no_trailer_no_tagline(app, tmp_path, monkeypatch):
    """Sans fiche film (tmdb_id=0 ou erreur), pas de bouton BA ni de tagline, pas de crash."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)

    class NoMovieClient(StubClient):
        def movie(self, tmdb_id):
            raise RuntimeError("pas de fiche")

    page = MediaDetailPage(client=NoMovieClient())
    page.show_media(TorrentResult(title="X", uri="magnet:x", media_type="movie", extra={"tmdb_id": 1}))
    _wait_workers(page)
    assert page.trailer_btn.isHidden()
    assert page.tagline_label.text() == ""
    page.close()
    page.deleteLater()
