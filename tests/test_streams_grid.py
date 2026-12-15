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
