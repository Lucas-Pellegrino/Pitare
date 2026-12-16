"""Tests des fonctions pures de la grille de streams (lots A/B/C)."""
from pitare.ui.rows import (
    quality_tier, seeders_health, seeders_per_go, size_bucket,
)


def test_quality_tier():
    assert quality_tier("1080p WEB-DL") == "1080p"
    assert quality_tier("720p HDTV") == "720p"
    assert quality_tier("2160p 4K UHD") == "4k"
    assert quality_tier("4K") == "4k"
    assert quality_tier("") == "other"
    assert quality_tier("DVDRip") == "other"


def test_seeders_health_seuils_alignes_chip_10():
    assert seeders_health(150) == "ok"
    assert seeders_health(100) == "ok"
    assert seeders_health(99) == "warn"
    assert seeders_health(10) == "warn"
    assert seeders_health(9) == "low"
    assert seeders_health(0) == "low"


def test_seeders_per_go():
    go = 1024 ** 3
    assert seeders_per_go(2 * go, 100) == 50.0
    assert seeders_per_go(0, 100) is None
    assert seeders_per_go(-1, 100) is None


def test_size_bucket():
    mo = 1024 ** 2
    assert size_bucket(300 * mo) == "<500 Mo"
    assert size_bucket(500 * mo) == "500 Mo-2 Go"
    assert size_bucket(2 * 1024 * mo) == "500 Mo-2 Go"
    assert size_bucket(2 * 1024 * mo + 1) == ">2 Go"
    assert size_bucket(0) == "<500 Mo"


def _s(title, uri, quality="", size=0, seeders=0, source=""):
    from pitare.daemon.client import TorrentResult
    return TorrentResult(title=title, uri=uri, quality=quality, size=size, seeders=seeders, source=source)


def test_filter_streams_combines_all_criteria():
    from pitare.ui.rows import filter_streams
    streams = [
        _s("Ranma 1/2 S01E34 1080p", "magnet:?xt=1", quality="1080p", size=1500 * 1024**2, seeders=120, source="LimeTorrents"),
        _s("Ranma 1/2 S01E34 720p", "magnet:?xt=2", quality="720p", size=700 * 1024**2, seeders=30, source="RuTor"),
        _s("Autre série E34 1080p", "magnet:?xt=3", quality="1080p", size=3 * 1024**3, seeders=5, source="LimeTorrents"),
    ]
    out = filter_streams(streams, text="ranma", quality="1080p", min_seeders=10)
    assert [s.uri for s in out] == ["magnet:?xt=1"]
    out = filter_streams(streams, exclude="ranma", size_bucket_label=">2 Go")
    assert [s.uri for s in out] == ["magnet:?xt=3"]
    out = filter_streams(streams, providers=["RuTor"])
    assert [s.uri for s in out] == ["magnet:?xt=2"]
    assert filter_streams(streams) == streams  # aucun critère = tout


def test_quality_table_item_paints_nothing_and_sorts_by_tier():
    """2026-12-16 : l'item qualité ne peint aucun texte (le chip cellWidget affiche seul le
    badge) et trie sur UserRole par rang de tier 4k > 1080p > 720p > autre."""
    from PySide6.QtCore import Qt
    from pitare.ui.rows import QualityTableItem
    items = []
    for q in ("1080p", "4k", "720p", "HDTV"):
        it = QualityTableItem("")
        it.setData(Qt.ItemDataRole.UserRole, q)
        items.append(it)
    assert all(it.text() == "" for it in items)
    assert [it.data(Qt.ItemDataRole.UserRole) for it in sorted(items, reverse=True)] == ["4k", "1080p", "720p", "HDTV"]
