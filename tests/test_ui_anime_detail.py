"""Tests offscreen du fallback anime (sans tmdb_id) dans MediaDetailPage :
saisons/episodes synthetiques depuis AniList, streams par recherche texte."""

import os

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import ElementumClient, TorrentResult
from pitare.ui.media_detail_page import MediaDetailPage


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


class FakeSession:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def request(self, method, url, params=None, json=None, timeout=None, stream=False):
        self.calls.append((method, url, params))
        for route in self.routes:
            if url.endswith(route[0]):
                payload = route[1]
                if isinstance(payload, list):  # NDJSON
                    class R:
                        status_code = 200
                        headers = {"Content-Type": "application/x-ndjson"}
                        def iter_lines(self, decode_unicode=False):
                            return iter(payload)
                    return R()
                class R:
                    status_code = 200
                    headers = {"Content-Type": "application/json"}
                    def json(self):
                        return payload
                return R()
        raise AssertionError(f"route inconnue: {url}")


def _wait_worker(page, timeout=5.0):
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        w = page._worker
        if w is None or not w.isRunning():
            QTest.qWait(20)
            return True
        w.wait(200)
        QTest.qWait(20)
    return False


def test_ui_anime_sans_tmdb_affiche_saisons_synthetiques(app):
    client = ElementumClient(session=FakeSession([]))
    page = MediaDetailPage(client)
    media = TorrentResult(
        title="Mon Anime", uri="", media_type="show",
        extra={"tmdb_id": 0, "anime": True, "anilist_id": 42, "episodes_count": 12},
    )
    page.show_media(media)
    _wait_worker(page)
    QTest.qWait(50)
    assert page.view == "seasons"
    assert page.list_area.count() == 1  # une saison synthetique
    season = page.list_area.item(0).data(256)
    assert season["season_number"] == 1 and season["episode_count"] == 12
    page._stop_worker()
    page.loader.stop()
    page.deleteLater()


def test_ui_anime_sans_tmdb_episodes_puis_streams_texte(app):
    lines = [
        '{"type":"progress","done":1,"total":1,"waiting":null}',
        '{"type":"streams","streams":[{"uri":"magnet:?xt=urn:btih:' + "a" * 40 + '","name":"Mon Anime S01E03","provider":"Nyaa","seeds":50,"size_bytes":1000}]}',
        '{"type":"results","streams":[{"uri":"magnet:?xt=urn:btih:' + "a" * 40 + '","name":"Mon Anime S01E03","provider":"Nyaa","seeds":50,"size_bytes":1000}]}',
    ]
    sess = FakeSession([("/api/search/torrents", lines)])
    client = ElementumClient(session=sess)
    page = MediaDetailPage(client)
    media = TorrentResult(
        title="Mon Anime", uri="", media_type="show",
        extra={"tmdb_id": 0, "anime": True, "anilist_id": 42, "episodes_count": 12},
    )
    page.show_media(media)
    _wait_worker(page)
    QTest.qWait(50)
    page.open_season(1)  # episodes synthetiques, sans appel daemon
    _wait_worker(page)
    QTest.qWait(50)
    assert page.view == "episodes"
    assert page.list_area.count() == 12
    page.open_episode(1, 3)
    _wait_worker(page)
    QTest.qWait(50)
    assert page.view == "streams"
    assert len(page.streams) == 1
    # la recherche est bien texte : 'Mon Anime S01E03'
    assert any(c[2] and c[2].get("query") == "Mon Anime S01E03" for c in sess.calls)
    page._stop_worker()
    page.loader.stop()
    page.deleteLater()


def test_open_episode_uses_multi_query_search(app, tmp_path, monkeypatch):
    """La fiche épisode lance streams_progressive_multi (SxxEyy + absolu + alt titles)."""
    import pitare.ui.media_detail_page as mdp

    calls = []
    class SpyClient:
        def show(self, tmdb_id, lang=None):
            return {"seasons": [{"season_number": 1, "episode_count": 12}]}
        def streams_progressive(self, *a, **k):
            return []
        def streams_progressive_multi(self, title, season, episode, alt_titles=None, absolute=None, progress_cb=None, streams_cb=None, cancel_event=None, **kw):
            calls.append({"title": title, "season": season, "episode": episode,
                          "alt_titles": alt_titles, "absolute": absolute, **kw})
            return []
        def streams(self, *a, **k):
            return []

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = mdp.MediaDetailPage(SpyClient())
    anime = TorrentResult(title="Naruto", uri="", media_type="show",
                          extra={"anime": True, "anilist_id": 20, "episodes_count": 12,
                                 "title_english": "Naruto EN", "title_native": "ナルト"})
    page.show_media(anime)
    _wait_worker(page)
    page.open_episode(1, 2)
    assert _wait_worker(page)
    assert calls, "streams_progressive_multi doit etre appele"
    c = calls[0]
    assert c["title"] == "Naruto" and c["season"] == 1 and c["episode"] == 2
    assert "Naruto EN" in (c["alt_titles"] or []) and "ナルト" in (c["alt_titles"] or [])
    assert c["absolute"] == 2  # mono-saison synthétique : absolu = épisode
    assert c["last_season"] == 1 and c["season_episode_count"] == 12  # contexte saisons transmis
    page.deleteLater()
