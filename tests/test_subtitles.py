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


def test_pick_subtitle_never_returns_undemanded_language():
    """Aucune langue demandee dispo -> None (PAS de repli sur une langue non
    demandee : un .srt en allemand quand on a demande fr/en est hors sujet)."""
    found = [FakeSub("de", 99)]
    assert pick_subtitle(found, ["fr", "en"]) is None
    found2 = [FakeSub("de", 99), FakeSub("en", 10)]
    s2 = pick_subtitle(found2, ["fr", "en"])
    assert s2.language.alpha2 == "en"


def test_pick_subtitle_empty():
    assert pick_subtitle([], ["fr"]) is None


def test_subtitle_search_name_episode():
    assert subtitle_search_name({"series_title": "Shingeki no Kyojin", "season": 2, "episode": 2}) == "Shingeki no Kyojin S02E02"
    assert subtitle_search_name({"series_title": "Naruto", "season": 1, "episode": 220}) == "Naruto S01E220"


def test_subtitle_search_name_film_uses_fiche_title_and_year():
    """Film : pas de SxxEyy, mais le titre (+ annee) de la fiche vaut mieux que le
    titre brut du torrent (qui peut designer une autre oeuvre)."""
    assert subtitle_search_name({"series_title": "Dune", "year": 2021}) == "Dune 2021"
    assert subtitle_search_name({"title": "Dune", "year": 2021}) == "Dune 2021"
    assert subtitle_search_name({"show_title": "Dune", "year": 2021}) == "Dune 2021"
    assert subtitle_search_name({"series_title": "Dune"}) == "Dune"
    assert subtitle_search_name({"series_title": "Dune", "release_date": "2021-10-22"}) == "Dune 2021"
    assert subtitle_search_name({"title": "Dune", "first_air_date": "2021-10-22"}) == "Dune 2021"


def test_subtitle_search_name_raw_or_empty():
    assert subtitle_search_name({}) is None
    assert subtitle_search_name({"season": 1, "episode": 2}) is None


def test_resolve_languages_explicit_none_choice_disables_subtitles():
    """Dialogue : « Sans sous-titres » (chosen='') -> AUCUN telechargement,
    meme si un setting de langue est configure."""
    from pitare.subtitles import resolve_languages
    assert resolve_languages("", "fr", "en") == []


def test_resolve_languages_dialog_choice_then_fallback():
    from pitare.subtitles import resolve_languages
    assert resolve_languages("de", "fr", "en") == ["de", "en"]


def test_resolve_languages_no_dialog_uses_settings():
    from pitare.subtitles import resolve_languages
    assert resolve_languages(None, "fr", "en") == ["fr", "en"]
    assert resolve_languages(None, "fr", "fr") == ["fr"]


def test_download_subtitle_writes_srt_end_to_end(monkeypatch, tmp_path):
    """Regression: subliminal 2.8 (cache dbm, set de langues, subtitle.content).
    Le .srt est bien ecrit avec la langue prioritaire choisie."""
    import subliminal
    from babelfish import Language

    class FakeSub:
        language = Language.fromietf("fr")
        score = 80
        content = b"1\n00:00:01,000 --> 00:00:02,000\nBonjour\n"

    captured = {}

    def fake_download(videos, languages, only_one=False, **kw):
        captured["langs_type"] = type(languages).__name__
        captured["only_one"] = only_one
        return {videos[0]: [FakeSub(), type("S", (), {"language": Language.fromietf("en"), "score": 99, "content": b"Hi"})()]}

    monkeypatch.setattr(subliminal, "download_best_subtitles", fake_download)
    from pitare.subtitles import download_subtitle

    p = download_subtitle("Big Buck Bunny 2008 1080p", ["fr", "en"], tmp_path)
    assert captured["langs_type"] == "set"  # list -> TypeError dans subliminal 2.8
    assert captured["only_one"] is False
    assert p is not None and p.name.endswith(".fr.srt")
    assert "Bonjour" in p.read_text(encoding="utf-8")
