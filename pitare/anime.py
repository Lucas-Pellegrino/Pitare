"""Catalogue anime via l'API GraphQL ouverte AniList (sans cle, ~90 req/min).

Module pur (sans Qt) : requetes GraphQL, parsing en AnimeEntry, resolution
du tmdb_id via le daemon TMDB (avec cache disque), et conversion en
TorrentResult compatible avec la MediaDetailPage existante.
"""

from __future__ import annotations

import datetime
import json
import logging
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

import requests

log = logging.getLogger(__name__)

ANILIST_URL = "https://graphql.anilist.co"

# TMDB : combo qui isole les animés (mesuré 2026-12-13 : discover/tv genres=16 + kw=210024
# -> 4444 séries 100 % original_language=ja ; genre 16 seul -> pollué par Simpsons & co).
ANIME_TMDB_GENRE = "16"        # genre TMDB Animation
ANIME_TMDB_KEYWORD = "210024"  # keyword TMDB "anime"


def anime_tmdb_params(air_days: int = 0, sort: str = "popularity.desc", origins: list | None = None) -> dict:
    """Params /api/{movies,shows}/discover pour isoler les animés TMDB. `with_keywords=210024`
    (keyword « anime » = productions japonaises) ; `anime_pool=<codes pays>` (patch daemon 0006)
    élargit en OR : genre 16 (Animation) + with_origin_country=<codes> — un daemon plus ancien
    ignore anime_pool silencieusement (retombe sur le keyword seul, détecté via
    ElementumClient.discover_params). `air_days` filtre sur la date du dernier épisode diffusé
    (air_date.gte/lte = last_air_date côté TMDB, patch 0004). Aucun vote_count.gte : les listes
    TMDB anime ne filtrent plus sur le nombre de votes (2026-12-14)."""
    params = {"with_genres": ANIME_TMDB_GENRE, "with_keywords": ANIME_TMDB_KEYWORD, "sort_by": sort}
    if origins:
        codes = ",".join(str(o).upper() for o in origins if o)
        if codes:
            params["anime_pool"] = codes
    if air_days:
        today = datetime.date.today()
        params["air_date.gte"] = str(today - datetime.timedelta(days=air_days))
        params["air_date.lte"] = str(today)
    return params

_MEDIA_FIELDS = """
  id idMal
  title { romaji english native }
  episodes seasonYear format status meanScore popularity
  genres tags { name }
  coverImage { large } bannerImage description(asHtml: false)
  studios(isMain: true) { nodes { name } }
"""

# Requete unique : tous les filtres de Page.media sont des args optionnels
# (null = non filtre). MEDIA_FILTER_ARGS mappe nom UI -> nom d'arg GraphQL.
MEDIA_FILTER_ARGS = {
    "format": "format",            # MediaFormat
    "status": "status",            # MediaStatus
    "source": "source",            # MediaSource
    "genre": "genre",              # String
    "tag": "tag",                  # String
    "seasonYear": "seasonYear",    # Int
    "season": "season",            # MediaSeason
    "countryOfOrigin": "countryOfOrigin",  # CountryCode
    "isAdult": "isAdult",          # Boolean
    "averageScore_greater": "averageScore_greater",  # Int 0-100
    "episodes_greater": "episodes_greater",          # Int
    "duration_greater": "duration_greater",          # Int (minutes)
    "genre_in": "genre_in",            # [String]
    "genre_not_in": "genre_not_in",    # [String]
    "tag_in": "tag_in",                # [String]
    "tag_not_in": "tag_not_in",        # [String]
    "startDate_greater": "startDate_greater",  # FuzzyDateInt (ex. 20200000)
    "startDate_lesser": "startDate_lesser",    # FuzzyDateInt
}

_FILTER_VAR_TYPES = {
    "format": "MediaFormat", "status": "MediaStatus", "source": "MediaSource",
    "season": "MediaSeason", "countryOfOrigin": "CountryCode",
    "genre": "String", "tag": "String", "seasonYear": "Int", "isAdult": "Boolean",
    "averageScore_greater": "Int", "episodes_greater": "Int", "duration_greater": "Int",
    "genre_in": "[String]", "genre_not_in": "[String]",
    "tag_in": "[String]", "tag_not_in": "[String]",
    "startDate_greater": "FuzzyDateInt", "startDate_lesser": "FuzzyDateInt",
}

_BROWSE_ARGS = ", ".join(f"${k}: {_FILTER_VAR_TYPES[k]}" for k in MEDIA_FILTER_ARGS)
_BROWSE_APPLY = ", ".join(f"{k}: ${k}" for k in MEDIA_FILTER_ARGS)

SEARCH_QUERY = (
    "query ($search: String, $page: Int, $perPage: Int) {\n"
    "  Page(page: $page, perPage: $perPage) {\n"
    "    media(type: ANIME, search: $search, sort: [POPULARITY_DESC]) {\n"
    f"      {_MEDIA_FIELDS}\n"
    "    }\n  }\n}"
)

LIST_QUERY = (
    "query ($page: Int, $perPage: Int, $sort: [MediaSort], $seasonYear: Int, $season: MediaSeason) {\n"
    "  Page(page: $page, perPage: $perPage) {\n"
    "    media(type: ANIME, sort: $sort, seasonYear: $seasonYear, season: $season) {\n"
    f"      {_MEDIA_FIELDS}\n"
    "    }\n  }\n}"
)

BROWSE_QUERY = (
    "query ($page: Int, $perPage: Int, $sort: [MediaSort], $search: String, "
    + _BROWSE_ARGS
    + ") {\n"
    "  Page(page: $page, perPage: $perPage) {\n"
    "    pageInfo { total hasNextPage }\n"
    f"    media(type: ANIME, sort: $sort, search: $search, {_BROWSE_APPLY}) {{\n"
    f"      {_MEDIA_FIELDS}\n"
    "    }\n  }\n}"
)

GENRE_COLLECTION_QUERY = "query { GenreCollection }"
TAG_COLLECTION_QUERY = "query { TagCollection { name category } }"


class AniListError(Exception):
    """AniList injoignable ou erreur GraphQL."""


@dataclass
class AnimeEntry:
    anilist_id: int
    title: str
    title_english: str = ""
    title_native: str = ""
    year: int = 0
    episodes: int = 0
    format: str = ""
    status: str = ""
    score: float = 0.0
    popularity: int = 0
    genres: list = field(default_factory=list)
    cover: str = ""
    banner: str = ""
    description: str = ""
    studio: str = ""
    id_mal: int = 0


def anilist_graphql(query: str, variables: dict, session=None, timeout: float = 20.0) -> dict:
    """POST GraphQL AniList. Retourne le dict 'data'. Leve AniListError sinon."""
    sess = session or requests.Session()
    try:
        resp = sess.post(ANILIST_URL, json={"query": query, "variables": variables}, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()
    except requests.RequestException as exc:
        raise AniListError(f"AniList injoignable: {exc}") from exc
    if not isinstance(payload, dict):
        raise AniListError("AniList: reponse inattendue")
    if payload.get("errors"):
        raise AniListError(f"AniList: {payload['errors']}")
    return payload.get("data") or {}


def parse_media(m: dict) -> AnimeEntry:
    title = m.get("title") or {}
    cover = (m.get("coverImage") or {}).get("large") or ""
    studios = (m.get("studios") or {}).get("nodes") or []
    try:
        score = float(m.get("meanScore") or 0) / 10.0
    except (TypeError, ValueError):
        score = 0.0
    return AnimeEntry(
        anilist_id=int(m.get("id") or 0),
        title=str(title.get("romaji") or title.get("english") or title.get("native") or ""),
        title_english=str(title.get("english") or ""),
        title_native=str(title.get("native") or ""),
        year=int(m.get("seasonYear") or 0),
        episodes=int(m.get("episodes") or 0),
        format=str(m.get("format") or ""),
        status=str(m.get("status") or ""),
        score=score,
        popularity=int(m.get("popularity") or 0),
        genres=[str(g) for g in (m.get("genres") or [])],
        cover=str(cover),
        banner=str(m.get("bannerImage") or ""),
        description=str(m.get("description") or ""),
        studio=str(studios[0].get("name") or "") if studios else "",
        id_mal=int(m.get("idMal") or 0),
    )


def _page_media(data: dict) -> list:
    page = data.get("Page") or {}
    return [parse_media(m) for m in page.get("media") or [] if isinstance(m, dict)]


def search_anime(text: str, page: int = 1, per_page: int = 24, session=None) -> list:
    """Recherche texte AniList, tri popularity desc."""
    data = anilist_graphql(
        SEARCH_QUERY, {"search": text, "page": page, "perPage": per_page}, session=session
    )
    return _page_media(data)


def list_anime(
    sort: str = "POPULARITY_DESC",
    page: int = 1,
    per_page: int = 24,
    season_year: int = 0,
    season: str = "",
    session=None,
) -> list:
    """Liste d'anime : sort ex. 'POPULARITY_DESC', 'TRENDING_DESC', 'SCORE_DESC'.

    season_year/season : ex. 2026 + 'FALL' pour la saison en cours.
    """
    variables = {"page": page, "perPage": per_page, "sort": [sort]}
    if season_year:
        variables["seasonYear"] = int(season_year)
    if season:
        variables["season"] = season
    data = anilist_graphql(LIST_QUERY, variables, session=session)
    return _page_media(data)


def browse_anime_page(
    search: str = "",
    page: int = 1,
    per_page: int = 24,
    sort: str = "POPULARITY_DESC",
    filters: dict | None = None,
    session=None,
) -> tuple[list[AnimeEntry], bool, int]:
    """Requete unifiee AniList avec pagination exacte (Page.pageInfo).

    Retourne (entries, has_more, total). filters : cles de MEDIA_FILTER_ARGS
    (format, status, source, genre, genre_in, genre_not_in, tag, tag_in,
    tag_not_in, seasonYear, season, startDate_greater, startDate_lesser,
    countryOfOrigin, isAdult, averageScore_greater, episodes_greater,
    duration_greater). Valeurs vides/None ignorees.
    """
    variables = {"page": int(page), "perPage": int(per_page), "sort": [sort]}
    if search:
        variables["search"] = search
    for key, arg in MEDIA_FILTER_ARGS.items():
        value = (filters or {}).get(key)
        if value is None or value == "":
            continue
        variables[arg] = value
    data = anilist_graphql(BROWSE_QUERY, variables, session=session)
    page_obj = data.get("Page") or {}
    entries = [parse_media(m) for m in page_obj.get("media") or [] if isinstance(m, dict)]
    page_info = page_obj.get("pageInfo") or {}
    has_more = bool(page_info.get("hasNextPage"))
    try:
        total = int(page_info.get("total") or 0)
    except (TypeError, ValueError):
        total = 0
    return entries, has_more, total


def browse_anime(
    page: int = 1,
    per_page: int = 24,
    sort: str = "POPULARITY_DESC",
    search: str = "",
    filters: dict | None = None,
    session=None,
) -> list:
    """Requete unifiee AniList : search texte + tous les filtres de Page.media.

    Retourne la liste seule (compat) ; voir browse_anime_page pour
    has_more/total. filters : cles de MEDIA_FILTER_ARGS. Valeurs vides/None
    ignorees.
    """
    entries, _, _ = browse_anime_page(
        search=search, page=page, per_page=per_page, sort=sort,
        filters=filters, session=session,
    )
    return entries


_genre_cache: list | None = None


def genre_collection(session=None, refresh: bool = False) -> list:
    """Liste des genres AniList (GenreCollection), mise en cache process."""
    global _genre_cache
    if _genre_cache is not None and not refresh:
        return _genre_cache
    data = anilist_graphql(GENRE_COLLECTION_QUERY, {}, session=session)
    genres = data.get("GenreCollection") or []
    _genre_cache = [str(g) for g in genres if isinstance(g, str)]
    return _genre_cache


class TmdbResolver:
    """Resout le tmdb_id d'un anime via la recherche TMDB du daemon.

    Cache JSON disque (anilist_id -> tmdb_id, 0 si aucun match) : un anime
    n'est resolu qu'une seule fois.
    """

    def __init__(self, client, cache_path) -> None:
        self.client = client
        self.cache_path = Path(cache_path)
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._cache_lock = threading.Lock()
        try:
            raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
            self._cache = raw if isinstance(raw, dict) else {}
        except Exception:
            self._cache = {}

    def _save_cache(self) -> None:
        """Écriture atomique + lock (appelé depuis plusieurs workers)."""
        with self._cache_lock:
            try:
                tmp = self.cache_path.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(self._cache), encoding="utf-8")
                os.replace(tmp, self.cache_path)
            except OSError:
                pass

    def resolve(self, entry: AnimeEntry) -> int:
        key = str(entry.anilist_id)
        if key in self._cache:
            return int(self._cache[key])
        tmdb_id = 0
        failed = False  # daemon indisponible : on NE met PAS 0 en cache (constat #7)
        mt = "movie" if (entry.format or "").upper() == "MOVIE" else "show"
        for q in (entry.title, entry.title_english):
            if not q:
                continue
            try:
                hits = self.client.search(q, mt)
            except Exception as exc:  # daemon down : pas de resolution, fallback texte
                log.warning("tmdb resolve: %s", exc)
                failed = True
                break
            best = 0
            for h in hits:
                extra = h.extra if isinstance(h.extra, dict) else {}
                year = extra.get("year") or str(extra.get("first_air_date") or "")[:4]
                try:
                    year = int(year)
                except (TypeError, ValueError):
                    year = 0
                candidate = int(extra.get("tmdb_id") or 0)
                if not candidate:
                    continue
                if entry.year and year and abs(year - entry.year) <= 1:
                    best = candidate
                    break
                if not best:
                    best = candidate
            if best:
                tmdb_id = best
                break
        if not failed:
            # seul un négatif confirmé (daemon OK, aucun match) est mis en cache ;
            # une panne temporaire ne fige pas l'anime sans fiche TMDB
            self._cache[key] = tmdb_id
            self._save_cache()
        return tmdb_id

    def resolve_by_title(self, title: str, year: int = 0) -> int:
        """Resout un tmdb_id par titre seul (oeuvre AniList sans tmdb_id connu).

        Cache disque sur la cle 'title:<titre>' : une oeuvre n'est resolue qu'une fois.
        """
        key = f"title:{title.strip().lower()}"
        if key in self._cache:
            return int(self._cache[key])
        tmdb_id = 0
        failed = False
        try:
            hits = self.client.search(title, "show")
        except Exception as exc:  # daemon down : pas de resolution, et PAS de cache de 0 (constat #7)
            log.warning("tmdb resolve_by_title: %s", exc)
            hits = []
            failed = True
        best = 0
        for h in hits:
            extra = h.extra if isinstance(h.extra, dict) else {}
            y = extra.get("year") or str(extra.get("first_air_date") or "")[:4]
            try:
                y = int(y)
            except (TypeError, ValueError):
                y = 0
            candidate = int(extra.get("tmdb_id") or 0)
            if not candidate:
                continue
            if year and y and abs(y - year) <= 1:
                best = candidate
                break
            if not best:
                best = candidate
        tmdb_id = best
        if not failed:
            self._cache[key] = tmdb_id
            self._save_cache()
        return tmdb_id


def anime_to_result(entry: AnimeEntry, tmdb_id: int = 0) -> "TorrentResult":
    """Convertit une entree AniList en TorrentResult compatible MediaDetailPage."""
    from .daemon.client import TorrentResult  # import tardif : evite le cycle anime -> daemon.client

    return TorrentResult(
        title=entry.title,
        uri="",
        quality="",
        media_type="movie" if (entry.format or "").upper() == "MOVIE" else "show",
        extra={
            "tmdb_id": int(tmdb_id),
            "anime": True,
            "anilist_id": entry.anilist_id,
            "title_english": entry.title_english,
            "title_native": entry.title_native,
            "episodes_count": entry.episodes,
            "format": entry.format,
            "status": entry.status,
            "poster": entry.cover,
            "image": entry.cover,
            "backdrop": entry.banner,
            "rating": entry.score,
            "vote_average": entry.score,
            "year": entry.year,
            "release_date": f"{entry.year}-01-01" if entry.year else "",
            "overview": entry.description,
            "genres": [{"id": 0, "name": g} for g in entry.genres],
            "studio": entry.studio,
        },
    )
