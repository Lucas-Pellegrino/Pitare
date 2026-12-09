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


def test_parse_media_handles_missing_fields():
    e = parse_media({"id": 5, "title": {"romaji": "X"}})
    assert e.title == "X" and e.episodes == 0 and e.score == 0.0 and e.genres == []
    assert e.cover == "" and e.year == 0 and e.studio == ""


def test_anilist_graphql_raises_on_errors():
    s = FakeSession({"errors": [{"message": "boom"}]})
    with pytest.raises(AniListError):
        anilist_graphql("query { x }", {}, session=s)
