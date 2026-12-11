"""Tests unitaires des sous-titres (pas de réseau) : sélection de langue et
nom de recherche construit depuis le contexte de la fiche."""

from babelfish import Language

from pitare.subtitles import pick_subtitle, subtitle_search_name


class FakeSub:
    def __init__(self, lang, score):
        self.language = Language.fromietf(lang)
        self.score = score


def test_pick_subtitle_prefers_primary_language_even_with_lower_score():
    """FR demandé en priorité : on prend le FR même si l'EN a un meilleur score."""
    found = [FakeSub("en", 95), FakeSub("fr", 60)]
    s = pick_subtitle(found, ["fr", "en"])
    assert s.language.alpha2 == "fr"


def test_pick_subtitle_best_score_within_primary_language():
    found = [FakeSub("fr", 60), FakeSub("fr", 88), FakeSub("en", 99)]
    s = pick_subtitle(found, ["fr", "en"])
    assert s.language.alpha2 == "fr" and s.score == 88


def test_pick_subtitle_falls_back_to_second_language():
    """Pas de FR dispo : on prend la langue suivante demandee (EN), pas une autre."""
    found = [FakeSub("de", 99), FakeSub("en", 50)]
    s = pick_subtitle(found, ["fr", "en"])
    assert s.language.alpha2 == "en"


def test_pick_subtitle_never_returns_undemanded_language_when_one_is_available():
    found = [FakeSub("de", 99)]
    s = pick_subtitle(found, ["fr", "en"])
    assert s.language.alpha2 == "de"  # aucune langue demandee dispo : meilleur score global
    found2 = [FakeSub("de", 99), FakeSub("en", 10)]
    s2 = pick_subtitle(found2, ["fr", "en"])
    assert s2.language.alpha2 == "en"


def test_pick_subtitle_empty():
    assert pick_subtitle([], ["fr"]) is None


def test_subtitle_search_name_episode():
    assert subtitle_search_name({"series_title": "Shingeki no Kyojin", "season": 2, "episode": 2}) == "Shingeki no Kyojin S02E02"
    assert subtitle_search_name({"series_title": "Naruto", "season": 1, "episode": 220}) == "Naruto S01E220"


def test_subtitle_search_name_film_or_raw():
    assert subtitle_search_name({"series_title": "Film"}) is None
    assert subtitle_search_name({}) is None
    assert subtitle_search_name({"season": 1, "episode": 2}) is None
