"""Tests offscreen de l'onglet Anime (AniList -> grille de cards)."""

import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from pitare.anime import AnimeEntry


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen).

    QT_QPA_PLATFORM n'est posée que le temps de la creation de la QApplication.
    """
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


class FakeClient:
    """Client daemon factice : aucune resolution TMDB (tmdb_id = 0)."""

    def search(self, q, t):
        return []


def _entries(n):
    return [AnimeEntry(anilist_id=i, title=f"Anime {i}", year=2020 + i, cover="") for i in range(1, n + 1)]


def _wait_worker(w):
    """Attend la fin du _FetchWorker demarre dans __init__ (sinon QThread orphelin)."""
    if w._worker is not None:
        w._worker.wait(10000)


def test_ui_anime_tab_renders_cards(app, monkeypatch, tmp_path):
    import pitare.ui.anime_tab as at

    monkeypatch.setattr(at, "list_anime", lambda *a, **k: _entries(5))
    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w._on_loaded(_entries(5))  # slot appele directement (test synchrone)
    assert w.grid.count() == 5
    r = w.grid.item(0).data(Qt.ItemDataRole.UserRole)
    assert r.extra["anime"] is True and r.extra["anilist_id"] == 1
    assert r.media_type == "show" and r.extra["tmdb_id"] == 0
    w.deleteLater()


def test_ui_anime_tab_open_media_signal(app, monkeypatch, tmp_path):
    import pitare.ui.anime_tab as at

    monkeypatch.setattr(at, "list_anime", lambda *a, **k: _entries(3))
    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w._on_loaded(_entries(3))
    received = []
    w.open_media.connect(received.append)
    w.grid.setCurrentRow(1)
    w._on_open()
    assert len(received) == 1 and received[0].extra["anilist_id"] == 2
    w.deleteLater()


def test_ui_anime_tab_stop_ends_running_worker(app, monkeypatch, tmp_path):
    """Regression crash au lancement : stop() doit terminer un worker en vol
    (sinon 'QThread: Destroyed while running' -> abort du process)."""
    import threading

    import pitare.ui.anime_tab as at

    release = threading.Event()

    def hanging(*a, **k):
        release.wait(10)
        return []

    monkeypatch.setattr(at, "list_anime", lambda *a, **k: [])  # init rapide
    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w._start(lambda: hanging())  # worker en vol
    worker = w._worker
    assert worker is not None and worker.isRunning()
    w.stop()
    assert w._worker is None
    release.set()
    worker.wait(5000)
    assert not worker.isRunning()
    w.deleteLater()


def test_ui_anime_tab_search_uses_search_anime(app, monkeypatch, tmp_path):
    import pitare.ui.anime_tab as at

    calls = []

    def fake_search(text, page=1, per_page=24, **k):
        calls.append(text)
        return _entries(2)

    monkeypatch.setattr(at, "list_anime", lambda *a, **k: [])
    monkeypatch.setattr(at, "search_anime", fake_search)
    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w.search_edit.setText("naruto")
    w._on_search()
    _wait_worker(w)
    assert calls == ["naruto"]
    w._on_loaded(_entries(2))
    assert w.grid.count() == 2
    w.deleteLater()
