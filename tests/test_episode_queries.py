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


def test_anime_mode_adds_absolute_variants_even_when_equal():
    """Mode anime : variantes en numérotation absolue pour TOUS les titres, même
    quand absolute == episode (cas mono-saison : fansubs 'Titre - 02')."""
    qs = build_episode_queries("Naruto", 1, 2, alt_titles=["Naruto EN"], absolute=2, anime=True)
    assert qs[0] == "Naruto S01E02"
    assert "Naruto S1E2" in qs
    assert "Naruto - 2" in qs and "Naruto E2" in qs and "Naruto 02" in qs
    assert "Naruto EN - 2" in qs and "Naruto EN S01E02" in qs
    assert len(qs) == len(set(qs))


def test_non_anime_keeps_restricted_absolute_variants():
    """Hors anime, comportement inchangé : pas de variantes absolues quand
    absolute == episode, et seules les SxxEyy pour les titres alternatifs."""
    qs = build_episode_queries("My Show", 1, 2, alt_titles=["My Show EN"], absolute=2)
    assert "My Show - 2" not in qs and "My Show E2" not in qs
    assert "My Show EN S01E02" in qs and "My Show EN S1E2" not in qs


def test_cleaned_title_variant_for_fractional_names():
    """'Ranma 1/2' -> variante avec titre nettoyé 'Ranma' (les trackers n'indexent
    pas toujours la fraction)."""
    qs = build_episode_queries("Ranma 1/2", 1, 18, absolute=18, anime=True)
    assert qs[0] == "Ranma 1/2 S01E18"        # titre original en premier
    assert "Ranma S01E18" in qs               # variante nettoyée
    assert "Ranma - 18" in qs                 # absolu aussi pour le titre nettoyé (anime)


def test_no_cleaned_variant_when_title_has_no_fraction():
    qs = build_episode_queries("Breaking Bad", 1, 2)
    assert not any(q.startswith("Breaking Bad ") and q.count(" ") == 1 for q in qs[1:2])
    assert qs == ["Breaking Bad S01E02", "Breaking Bad S1E2"]
