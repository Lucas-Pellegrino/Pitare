"""Tests de construction des queries de recherche d'épisode (SxxEyy + variantes)."""

from pitare.episode_queries import absolute_episode_number, build_episode_queries


def test_sxxeyy_always_first():
    qs = build_episode_queries("Naruto", 1, 2)
    assert qs[0] == "Naruto S01E02"


def test_variants_without_zero_and_absolute():
    qs = build_episode_queries("Naruto", 2, 3, absolute=27)
    assert qs[0] == "Naruto S02E03"
    assert "Naruto S2E3" in qs
    assert "Naruto - 27" in qs
    assert "Naruto E27" in qs


def test_absolute_equal_to_episode_not_duplicated():
    # S01E05 couvre déjà l'absolu 5 : pas de variantes absolues en plus
    qs = build_episode_queries("Naruto", 1, 5, absolute=5)
    assert qs == ["Naruto S01E05", "Naruto S1E5"]


def test_alt_titles_after_primary():
    qs = build_episode_queries("Naruto", 1, 2, alt_titles=["Naruto EN", "ナルト", "Naruto"])  # doublon filtré
    assert qs[0] == "Naruto S01E02"
    assert "Naruto EN S01E02" in qs
    assert "ナルト S01E02" in qs
    assert len(qs) == len(set(qs))


def test_no_duplicates_and_stable_order():
    qs = build_episode_queries("One Piece", 1, 1, alt_titles=["One Piece"], absolute=1)
    assert len(qs) == len(set(qs))
    assert qs[0] == "One Piece S01E01"


def test_absolute_episode_number_from_seasons():
    seasons = [
        {"season_number": 1, "episode_count": 12},
        {"season_number": 2, "episode_count": 24},
    ]
    assert absolute_episode_number(seasons, 2, 3) == 15  # 12 + 3
    assert absolute_episode_number(seasons, 1, 5) == 5
    assert absolute_episode_number([], 1, 5) == 5  # repli : l'épisode lui-même
    assert absolute_episode_number([{"season_number": 0, "episode_count": 3}], 1, 2) == 2  # specials S00 ignorés


def test_alt_titles_for_dedupes_skips_primary_and_missing():
    from pitare.episode_queries import alt_titles_for

    # sources dans l'ordre, clés d'une source dans l'ordre fixe, primary exclu
    assert alt_titles_for("Naruto", {"title_english": "Naruto EN", "original_title": "Naruto"},
                         {"original_title": "ナルト", "title_english": "Naruto EN"}) == ["Naruto EN", "ナルト"]
    assert alt_titles_for("", None, {"original_name": "X"}) == ["X"]
    assert alt_titles_for("Naruto", {"title_english": "Naruto"}) == []  # == primary -> exclu
    assert alt_titles_for("Naruto", {}) == []
