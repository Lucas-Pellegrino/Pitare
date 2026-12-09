"""Tests offscreen : la recherche globale prefere les entrees locales (bibliotheque)."""

import os
import time

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import TorrentResult
from pitare.ui.search_tab import SearchTab


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


class FakeClient:
    base_url = "http://127.0.0.1:65220"

    def search(self, query, media_type=None):
        return []  # pas de resultat TMDB : seuls les locaux doivent apparaitre

    def search_torrents(self, query, progress_cb=None):
        return []


def _wait_idle(tab, timeout=5.0):
    deadline = time.monotonic() + timeout
    while (tab._worker is not None and tab._worker.isRunning()) and time.monotonic() < deadline:
        tab._worker.wait(100)
        QTest.qWait(20)
    QTest.qWait(50)


def test_local_results_prepended_and_play_direct(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    local = [TorrentResult(title="Film Local", uri="magnet:?x=1", media_type="torrent", extra={"local": True})]
    played = []
    tab.play_requested.connect(played.append)

    tab.run_search("film", local=local)
    _wait_idle(tab)

    assert len(tab.results) == 1
    assert tab.results[0].title == "Film Local"
    assert tab.grid.count() == 1

    tab.grid.setCurrentRow(0)
    tab._on_open()
    assert len(played) == 1
    assert played[0].uri == "magnet:?x=1"
    tab.close()
    tab.deleteLater()


def test_no_local_results_keeps_tmdb_only(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    tab.run_search("rien")
    _wait_idle(tab)
    assert tab.results == []
    assert tab.grid.count() == 0
    tab.close()
    tab.deleteLater()
