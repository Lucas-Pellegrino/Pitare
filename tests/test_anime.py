import json

import pytest

from pitare.anime import AnimeEntry, AniListError, anilist_graphql, list_anime, parse_media, search_anime


class FakeResp:
    def __init__(self, payload):
        self._p = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._p


class FakeSession:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def post(self, url, json=None, timeout=None):
        self.calls.append((url, json, timeout))
        return FakeResp(self.payload)

    @property
    def last_variables(self):
        return self.calls[-1][1]["variables"]


SAMPLE = {"data": {"Page": {"media": [{
    "id": 21, "idMal": 21,
    "title": {"romaji": "ONE PIECE", "english": "One Piece", "native": "ワンピース"},
    "episodes": 1100, "seasonYear": 1999, "format": "TV", "status": "RELEASING",
    "meanScore": 87, "popularity": 776429,
    "genres": ["Action", "Adventure"], "tags": [{"name": "Shounen"}],
    "coverImage": {"large": "https://cover.jpg"}, "bannerImage": "https://banner.jpg",
    "description": "Pirates...", "studios": {"nodes": [{"name": "Toei Animation"}]},
}]}}}


def test_search_anime_parses_media():
    s = FakeSession(SAMPLE)
    results = search_anime("one piece", session=s)
    assert s.calls[0][0] == "https://graphql.anilist.co"
    assert len(results) == 1
    e = results[0]
    assert isinstance(e, AnimeEntry)
    assert e.anilist_id == 21 and e.title == "ONE PIECE" and e.year == 1999
    assert e.episodes == 1100 and e.format == "TV" and e.score == 8.7
    assert e.cover == "https://cover.jpg" and e.banner == "https://banner.jpg"
    assert e.genres == ["Action", "Adventure"]
    assert e.studio == "Toei Animation" and e.id_mal == 21


def test_list_anime_passes_sort_and_season():
    s = FakeSession(SAMPLE)
    results = list_anime(sort="SCORE_DESC", page=2, per_page=10, season_year=2026, season="FALL", session=s)
    variables = s.calls[0][1]["variables"]
    assert variables == {"page": 2, "perPage": 10, "sort": ["SCORE_DESC"], "seasonYear": 2026, "season": "FALL"}
    assert results[0].anilist_id == 21


def test_list_query_uses_valid_graphql_enum():
    # AniList renvoie 400 'Unknown type Season' si l'enum est faux (MediaSeason requis)
    from pitare.anime import LIST_QUERY

    assert "$season: MediaSeason" in LIST_QUERY
    assert "$season: Season)" not in LIST_QUERY


def test_browse_anime_maps_filters_and_skips_empty():
    from pitare.anime import browse_anime

    s = FakeSession(SAMPLE)
    browse_anime(page=1, per_page=10, sort="SCORE_DESC", search="naruto",
                 filters={"format": "TV", "genre": None, "seasonYear": 2024,
                          "averageScore_greater": 80, "tag": "", "isAdult": False},
                 session=s)
    variables = s.calls[0][1]["variables"]
    assert variables["search"] == "naruto"
    assert variables["format"] == "TV"
    assert variables["seasonYear"] == 2024
    assert variables["averageScore_greater"] == 80
    assert variables["isAdult"] is False
    assert "genre" not in variables and "tag" not in variables  # vides -> ignores


def test_browse_query_declares_all_filter_vars():
    from pitare.anime import BROWSE_QUERY, MEDIA_FILTER_ARGS

    for arg in MEDIA_FILTER_ARGS.values():
        assert f"${arg}:" in BROWSE_QUERY
        assert f"{arg}: ${arg}" in BROWSE_QUERY
    assert "$search: String" in BROWSE_QUERY


def test_parse_media_handles_missing_fields():
    e = parse_media({"id": 5, "title": {"romaji": "X"}})
    assert e.title == "X" and e.episodes == 0 and e.score == 0.0 and e.genres == []
    assert e.cover == "" and e.year == 0 and e.studio == ""


def test_anilist_graphql_raises_on_errors():
    s = FakeSession({"errors": [{"message": "boom"}]})
    with pytest.raises(AniListError):
        anilist_graphql("query { x }", {}, session=s)


# --- Task 2 : TmdbResolver + anime_to_result ---

from pitare.anime import TmdbResolver, anime_to_result
from pitare.daemon.client import TorrentResult


def test_resolver_picks_best_year_match(tmp_path):
    class FakeClient:
        def search(self, q, t):
            assert t == "show"
            return [
                TorrentResult(title="One Piece (1999)", uri="", extra={"tmdb_id": 111, "year": 1999}),
                TorrentResult(title="One Piece Film", uri="", extra={"tmdb_id": 222, "year": 2000}),
            ]

    r = TmdbResolver(FakeClient(), cache_path=tmp_path / "c.json")
    entry = AnimeEntry(anilist_id=21, title="ONE PIECE", year=1999)
    assert r.resolve(entry) == 111


def test_resolver_caches_and_returns_zero_on_no_match(tmp_path):
    class EmptyClient:
        def search(self, q, t):
            return []

    cache = tmp_path / "c.json"
    r = TmdbResolver(EmptyClient(), cache_path=cache)
    assert r.resolve(AnimeEntry(anilist_id=99, title="Inconnu", year=2020)) == 0
    assert json.loads(cache.read_text(encoding="utf-8")) == {"99": 0}

    class Boom:
        def search(self, q, t):
            raise AssertionError("ne doit pas etre appele (cache)")

    r2 = TmdbResolver(Boom(), cache_path=cache)
    assert r2.resolve(AnimeEntry(anilist_id=99, title="Inconnu", year=2020)) == 0


def test_resolver_survives_daemon_down(tmp_path):
    class DownClient:
        def search(self, q, t):
            raise RuntimeError("daemon injoignable")

    r = TmdbResolver(DownClient(), cache_path=tmp_path / "c.json")
    assert r.resolve(AnimeEntry(anilist_id=7, title="X", year=2001)) == 0


def test_resolver_does_not_cache_zero_on_daemon_error(tmp_path):
    """Constat #7 : une panne daemon ne fige pas un tmdb_id=0 en cache —
    au prochain resolve (daemon revenu), la recherche est retentée."""
    class DownClient:
        def search(self, q, t):
            raise RuntimeError("daemon injoignable")

    cache = tmp_path / "c.json"
    r = TmdbResolver(DownClient(), cache_path=cache)
    assert r.resolve(AnimeEntry(anilist_id=7, title="X", year=2001)) == 0
    assert not cache.exists() or json.loads(cache.read_text(encoding="utf-8")) == {}

    class UpClient:
        def search(self, q, t):
            return [TorrentResult(title="X (2001)", uri="", extra={"tmdb_id": 555, "year": 2001})]

    r2 = TmdbResolver(UpClient(), cache_path=cache)
    assert r2.resolve(AnimeEntry(anilist_id=7, title="X", year=2001)) == 555
    assert json.loads(cache.read_text(encoding="utf-8")) == {"7": 555}


def test_resolve_by_title_does_not_cache_zero_on_daemon_error(tmp_path):
    """Constat #7 (resolve_by_title) : daemon down -> 0 retourné mais JAMAIS persisté."""
    class DownClient:
        def search(self, q, t):
            raise RuntimeError("down")

    cache = tmp_path / "c.json"
    r = TmdbResolver(DownClient(), cache_path=cache)
    assert r.resolve_by_title("Inconnu", 2020) == 0
    assert not cache.exists() or json.loads(cache.read_text(encoding="utf-8")) == {}


def test_anime_to_result_extra_compatible_detail_page():
    e = AnimeEntry(anilist_id=21, title="ONE PIECE", year=1999, episodes=1100,
                   format="TV", score=8.7, genres=["Action"], cover="c", banner="b",
                   description="d", studio="Toei")
    r = anime_to_result(e, tmdb_id=30991)
    assert isinstance(r, TorrentResult)
    assert r.title == "ONE PIECE" and r.media_type == "show"
    assert r.extra["tmdb_id"] == 30991 and r.extra["anime"] is True
    assert r.extra["anilist_id"] == 21 and r.extra["episodes_count"] == 1100
    assert r.extra["poster"] == "c" and r.extra["backdrop"] == "b"
    assert r.extra["rating"] == 8.7 and r.extra["year"] == 1999
    assert r.extra["genres"] == [{"id": 0, "name": "Action"}]


def test_resolver_resolve_by_title(tmp_path):
    """Lot B : resolution TMDB par titre (pour les oeuvres AniList sans tmdb_id)."""
    from pitare.anime import TmdbResolver
    from pitare.daemon.client import TorrentResult

    class FakeClient:
        def __init__(self):
            self.calls = []

        def search(self, q, t):
            self.calls.append((q, t))
            return [
                TorrentResult(title="Naruto (2002)", uri="", extra={"tmdb_id": 20, "year": 2002}),
                TorrentResult(title="Naruto Shippuden", uri="", extra={"tmdb_id": 30, "year": 2007}),
            ]

    client = FakeClient()
    cache = tmp_path / "c.json"
    r = TmdbResolver(client, cache_path=cache)
    assert r.resolve_by_title("Naruto", 2002) == 20
    assert client.calls == [("Naruto", "show")]
    # cache disque : second appel sans requete
    assert r.resolve_by_title("Naruto", 2002) == 20
    assert len(client.calls) == 1
    # reload depuis le disque
    r2 = TmdbResolver(client, cache_path=cache)
    assert r2.resolve_by_title("Naruto", 2002) == 20
    assert len(client.calls) == 1


def test_resolver_resolve_by_title_no_match(tmp_path):
    from pitare.anime import TmdbResolver

    class EmptyClient:
        def search(self, q, t):
            return []

    r = TmdbResolver(EmptyClient(), cache_path=tmp_path / "c.json")
    assert r.resolve_by_title("Inconnu", 2020) == 0


def test_anime_to_result_exposes_alt_titles():
    entry = AnimeEntry(anilist_id=1, title="Naruto", title_english="Naruto EN", title_native="ナルト")
    r = anime_to_result(entry, tmdb_id=20)
    assert r.extra["title_english"] == "Naruto EN"
    assert r.extra["title_native"] == "ナルト"


def test_parse_media_native_title():
    m = {"id": 20, "title": {"romaji": "Naruto", "english": "Naruto EN", "native": "ナルト"},
         "seasonYear": 2002, "episodes": 220}
    e = parse_media(m)
    assert e.title == "Naruto" and e.title_english == "Naruto EN" and e.title_native == "ナルト"



# --- Task 10 : filtres etendus + browse_anime_page (pageInfo hasNextPage/total) ---

def test_browse_query_declares_new_filter_args_and_pageinfo():
    from pitare.anime import BROWSE_QUERY

    q = BROWSE_QUERY
    for arg in ("genre_in", "genre_not_in", "tag_in", "tag_not_in",
                "startDate_greater", "startDate_lesser", "season"):
        assert ("$" + arg) in q, arg
    assert "pageInfo" in q and "hasNextPage" in q and "total" in q


def test_browse_anime_page_returns_entries_has_more_total():
    from pitare.anime import browse_anime_page

    media = SAMPLE["data"]["Page"]["media"]
    payload = {"data": {"Page": {"pageInfo": {"total": 500, "hasNextPage": True}, "media": media}}}
    fake = FakeSession(payload)
    entries, has_more, total = browse_anime_page(
        filters={"genre_in": ["Action", "Aventure"], "startDate_greater": 20200000},
        page=1, per_page=50, session=fake)
    assert has_more is True and total == 500 and len(entries) == 1
    assert entries[0].anilist_id == 21
    sent_vars = fake.last_variables
    assert sent_vars["genre_in"] == ["Action", "Aventure"]
    assert sent_vars["startDate_greater"] == 20200000


def test_browse_anime_keeps_returning_plain_list():
    from pitare.anime import browse_anime

    fake = FakeSession(SAMPLE)
    out = browse_anime(page=1, per_page=24, sort="POPULARITY_DESC",
                       filters={"genre": "Action"}, session=fake)
    assert isinstance(out, list)
    assert len(out) == 1 and out[0].anilist_id == 21


def test_browse_anime_page_raises_anilist_error_on_graphql_errors():
    import pitare.anime as anime

    payload = {"errors": [{"message": "GraphQL error from AniList"}]}
    fake = FakeSession(payload)
    with pytest.raises(anime.AniListError):
        anime.browse_anime_page(session=fake)


def test_anime_tmdb_params_defaults():
    from pitare.anime import anime_tmdb_params

    p = anime_tmdb_params()
    assert p == {"with_genres": "16", "with_keywords": "210024", "sort_by": "popularity.desc"}
    assert "vote_count.gte" not in p  # plus de filtre sur le nombre de votes (2026-12-14)


def test_anime_tmdb_params_air_days_and_origins():
    import datetime

    from pitare.anime import anime_tmdb_params

    today = datetime.date.today()
    p = anime_tmdb_params(air_days=30, sort="vote_average.desc", origins=["fr", "CN"])
    assert p["air_date.gte"] == str(today - datetime.timedelta(days=30))
    assert p["air_date.lte"] == str(today)
    assert "vote_count.gte" not in p
    assert p["sort_by"] == "vote_average.desc"
    assert p["with_keywords"] == "210024"
    assert p["anime_pool"] == "FR,CN"  # pool OR : keyword 210024 OR (genre 16 + origines)


def test_anime_tmdb_params_no_origins_no_pool():
    from pitare.anime import anime_tmdb_params

    assert "anime_pool" not in anime_tmdb_params(origins=[])
    assert "anime_pool" not in anime_tmdb_params(origins=None)


def test_anime_movie_format_maps_to_movie_media_type():
    """Un film d'animation AniList (format=MOVIE) doit ouvrir en media_type='movie'
    (recherche 'Titre année'), pas en série avec saison synthétique S01E01."""
    e = AnimeEntry(anilist_id=99, title="Mon voisin Totoro", title_english="My Neighbor Totoro",
                   year=1988, episodes=1, format="MOVIE")
    r = anime_to_result(e, tmdb_id=0)
    assert r.media_type == "movie"  # avant : toujours "show"


def test_resolver_searches_movies_for_movie_format(tmp_path):
    """Le resolver TMDB interroge /api/search?type=movie pour un format MOVIE."""
    seen = []

    class FakeClient:
        def search(self, q, t):
            seen.append(t)
            return [TorrentResult(title="My Neighbor Totoro (1988)", uri="",
                                 extra={"tmdb_id": 129, "year": 1988})]

    r = TmdbResolver(FakeClient(), cache_path=tmp_path / "c.json")
    entry = AnimeEntry(anilist_id=99, title="Totoro", year=1988, format="MOVIE")
    assert r.resolve(entry) == 129
    assert seen and all(t == "movie" for t in seen)
