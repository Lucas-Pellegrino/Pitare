"""Tests du cache local read-only de la bibliothèque daemon (source de vérité)."""
import json

from pitare.daemon.client import TorrentResult
from pitare.daemon.library_cache import DaemonLibraryCache


def test_cache_roundtrip(tmp_path):
    c = DaemonLibraryCache(tmp_path / "lib_daemon.json")
    assert not c.is_in("movies", 550)
    c.set("movies", 550, True)
    assert c.is_in("movies", 550)
    c.set("movies", 550, False)
    assert not c.is_in("movies", 550)


def test_cache_persists_on_disk(tmp_path):
    p = tmp_path / "lib_daemon.json"
    c = DaemonLibraryCache(p)
    c.set("shows", 1399, True)
    raw = json.loads(p.read_text(encoding="utf-8"))
    assert raw["shows"] == [1399]
    c2 = DaemonLibraryCache(p)  # recharge depuis le disque
    assert c2.is_in("shows", 1399)


def test_cache_absent_or_corrupt_is_empty(tmp_path):
    p = tmp_path / "nope.json"
    c = DaemonLibraryCache(p)
    assert not c.is_in("movies", 1) and c.fetched_at == 0
    p.write_text("{pas du json", encoding="utf-8")
    c2 = DaemonLibraryCache(p)
    assert not c2.is_in("movies", 1)


def test_refresh_from_client_paginates_and_dedupes(tmp_path):
    class FakeClient:
        def library_list(self, kind, page=1):
            if kind == "movies":
                if page == 1:
                    return [TorrentResult(uri="", title="A", media_type="movie", extra={"tmdb_id": 550}),
                            TorrentResult(uri="", title="B", media_type="movie", extra={"tmdb_id": 551})]
                if page == 2:
                    return [TorrentResult(uri="", title="A2", media_type="movie", extra={"tmdb_id": 550})]
                return []
            if page == 1:
                return [TorrentResult(uri="", title="S", media_type="tv", extra={"tmdb_id": 1399})]
            return []

    c = DaemonLibraryCache(tmp_path / "c.json")
    n = c.refresh(FakeClient())
    assert n == 3
    assert c.is_in("movies", 550) and c.is_in("movies", 551) and c.is_in("shows", 1399)
    assert c.fetched_at > 0
    # persistance du refresh
    c2 = DaemonLibraryCache(tmp_path / "c.json")
    assert c2.is_in("movies", 551) and c2.fetched_at == c.fetched_at
