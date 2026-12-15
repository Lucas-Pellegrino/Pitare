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


def test_group_streams_by_provider_preserves_order():
    from pitare.ui.rows import group_streams_by_provider
    streams = [
        _s("a", "u1", source="B"),
        _s("b", "u2", source="A"),
        _s("c", "u3", source="B"),
        _s("d", "u4", source=""),
    ]
    groups = group_streams_by_provider(streams)
    assert [g[0] for g in groups] == ["B", "A", "-"]
    assert [s.uri for s in groups[0][1]] == ["u1", "u3"]
    assert groups[1] == ("A", [streams[1]])


def test_group_streams_should_group_threshold():
    from pitare.ui.rows import should_group_streams
    many = [_s(f"t{i}", f"u{i}", source=f"P{i % 3}") for i in range(16)]  # 16 résultats, 3 providers
    few = many[:10]
    assert should_group_streams(many) is True
    assert should_group_streams(few) is False
    assert should_group_streams(many[:16]) is True
    one_provider = [_s(f"t{i}", f"u{i}", source="P") for i in range(20)]
    assert should_group_streams(one_provider) is False  # 1 seul provider -> pas de groupe
