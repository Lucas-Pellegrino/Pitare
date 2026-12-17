"""Tests unitaires des sous-titres (pas de réseau) : nom de recherche depuis la
fiche, langues résolues, tri des candidats par pertinence, recherche (list sans
télécharger) et téléchargement du sous-titre choisi."""

from babelfish import Language

from pitare.subtitles import resolve_languages, subtitle_search_name


class FakeSub:
    def __init__(self, lang, score, provider="opensubtitles", hi=False, sid="1"):
        self.language = Language.fromietf(lang)
        self.score = score
        self.provider_name = provider
        self.hearing_impaired = hi
        self.id = sid
        self.content = b"1\n00:00:01,000 --> 00:00:02,000\nHi\n"


def test_sort_candidates_by_score_desc():
    from pitare.subtitles import sort_candidates
    subs = [FakeSub("fr", 60), FakeSub("fr", 88), FakeSub("en", 95)]
    out = sort_candidates(subs)
    assert [s.score for s in out] == [95, 88, 60]


def test_sort_candidates_filters_undemanded_languages():
    from pitare.subtitles import sort_candidates
    subs = [FakeSub("de", 99), FakeSub("fr", 60)]
    out = sort_candidates(subs, languages=["fr", "en"])
    assert [s.language.alpha2 for s in out] == ["fr"]


def test_sort_candidates_empty():
    from pitare.subtitles import sort_candidates
    assert sort_candidates([]) == []
    assert sort_candidates([], languages=["fr"]) == []


def test_search_subtitles_uses_list_subtitles_and_returns_sorted(monkeypatch, tmp_path):
    import pitare.subtitles as S
    calls = {}

    def fake_list_subtitles(videos, languages, **kw):
        video = next(iter(videos))
        calls["video_name"] = video.name
        calls["langs"] = sorted(l.alpha2 for l in languages)
        return {video: [FakeSub("en", 95), FakeSub("fr", 88), FakeSub("fr", 60)]}

    monkeypatch.setattr("subliminal.core.list_subtitles", fake_list_subtitles)
    out = S.search_subtitles("Some.Movie.2021.1080p", ["fr", "en"], tmp_path,
                             search_name="Some Movie 2021")
    assert calls["video_name"] == "Some Movie 2021"  # search_name prioritaire
    assert calls["langs"] == ["en", "fr"]
    assert [(s.language.alpha2, s.score) for s in out] == [("en", 95), ("fr", 88), ("fr", 60)]


def test_search_subtitles_falls_back_to_raw_name(monkeypatch, tmp_path):
    import pitare.subtitles as S
    seen = []

    def fake_list_subtitles(videos, languages, **kw):
        video = next(iter(videos))
        seen.append(video.name)
        return {video: [FakeSub("fr", 70)] if video.name == "Some.Movie.2021.1080p" else []}

    monkeypatch.setattr("subliminal.core.list_subtitles", fake_list_subtitles)
    out = S.search_subtitles("Some.Movie.2021.1080p", ["fr"], tmp_path,
                             search_name="Some Movie 2021")
    assert seen == ["Some Movie 2021", "Some.Movie.2021.1080p"]
    assert len(out) == 1 and out[0].language.alpha2 == "fr"


def test_search_subtitles_no_result_returns_empty(monkeypatch, tmp_path):
    import pitare.subtitles as S
    monkeypatch.setattr("subliminal.core.list_subtitles",
                        lambda videos, languages, **kw: {next(iter(videos)): []})
    assert S.search_subtitles("X.2021", ["fr"], tmp_path) == []


def test_search_subtitles_empty_languages_returns_empty(tmp_path):
    import pitare.subtitles as S
    assert S.search_subtitles("X.2021", [], tmp_path) == []


def test_download_chosen_writes_srt(monkeypatch, tmp_path):
    import pitare.subtitles as S

    def fake_download_subtitles(subs, **kw):
        for s in subs:
            s.content = b"1\n00:00:01,000 --> 00:00:02,000\nHello\n"

    monkeypatch.setattr("subliminal.core.download_subtitles", fake_download_subtitles)
    p = S.download_chosen(FakeSub("fr", 88, sid="42"), "Some.Movie.2021.1080p", tmp_path)
    assert p is not None and p.exists() and p.suffix == ".srt"
    assert b"Hello" in p.read_bytes()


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
    """« Sans sous-titres » (chosen='') -> AUCUN telechargement,
    meme si un setting de langue est configure."""
    assert resolve_languages("", "fr", "en") == []


def test_resolve_languages_dialog_choice_then_fallback():
    assert resolve_languages("de", "fr", "en") == ["de", "en"]


def test_resolve_languages_no_dialog_uses_settings():
    assert resolve_languages(None, "fr", "en") == ["fr", "en"]
    assert resolve_languages(None, "fr", "fr") == ["fr"]


def test_search_subtitles_computes_score_when_zero(monkeypatch, tmp_path):
    """list_subtitles ne calcule PAS le score (reste à 0) : search_subtitles doit
    le calculer via subliminal.compute_score(sub, video) avant de trier."""
    import pitare.subtitles as S

    class ZeroSub(FakeSub):
        def __init__(self, lang, sid):
            super().__init__(lang, 0, sid=sid)

    subs = [ZeroSub("fr", "a"), ZeroSub("en", "b"), ZeroSub("fr", "c")]
    scores = {"a": 40, "b": 95, "c": 88}

    def fake_list_subtitles(videos, languages, **kw):
        video = next(iter(videos))
        return {video: list(subs)}

    def fake_compute_score(sub, video, **kw):
        return scores[sub.id]

    monkeypatch.setattr("subliminal.core.list_subtitles", fake_list_subtitles)
    monkeypatch.setattr("subliminal.compute_score", fake_compute_score)
    out = S.search_subtitles("Some.Movie.2021.1080p", ["fr", "en"], tmp_path)
    assert [s.id for s in out] == ["b", "c", "a"]  # trié par score calculé
    assert [s.score for s in out] == [95, 88, 40]


def test_search_subtitles_keeps_existing_score(monkeypatch, tmp_path):
    """Si le provider fournit déjà un score, on ne le recalcule pas."""
    import pitare.subtitles as S

    def boom(sub, video, **kw):
        raise AssertionError("compute_score ne doit pas être appelé")

    monkeypatch.setattr("subliminal.core.list_subtitles",
                        lambda videos, languages, **kw: {next(iter(videos)): [FakeSub("fr", 77)]})
    monkeypatch.setattr("subliminal.compute_score", boom)
    out = S.search_subtitles("X.2021", ["fr"], tmp_path)
    assert out[0].score == 77
