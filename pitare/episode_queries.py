"""Construction des requêtes de recherche torrents pour un épisode.

La requête SxxEyy est TOUJOURS incluse et en premier. On ajoute les variantes
sans zéro (S1E2), le numéro absolu (anime : "Titre - 27", "Titre E27") quand on
le connaît, et les titres alternatifs (anglais / natif) en dernier.
"""

from __future__ import annotations


def absolute_episode_number(seasons: list[dict], season: int, episode: int) -> int:
    """Numéro absolu = épisodes des saisons 1..season-1 + episode.

    Sans information de saisons, repli sur l'épisode lui-même.
    """
    total = 0
    for s in seasons or []:
        try:
            sn = int(s.get("season_number") or 0)
            ec = int(s.get("episode_count") or 0)
        except (TypeError, ValueError):
            continue
        if 0 < sn < season:
            total += ec
    return total + episode


_ALT_TITLE_KEYS = ("title_english", "title_native", "original_title", "original_name")


def alt_titles_for(title: str, *sources) -> list[str]:
    """Titres alternatifs dédoubliqués depuis des dicts (extra du média AniList/TMDB,
    fiche show TMDB...) : clés title_english / title_native / original_title /
    original_name, dans cet ordre, en excluant le titre principal. Les trackers
    indexent le titre original/anglais, pas le titre localisé."""
    alt: list[str] = []
    primary = title or ""
    for src in sources:
        if not isinstance(src, dict):
            continue
        for k in _ALT_TITLE_KEYS:
            v = src.get(k)
            if v and str(v) not in alt and str(v) != primary:
                alt.append(str(v))
    return alt


def build_episode_queries(title: str, season: int, episode: int,
                          alt_titles: list[str] | None = None,
                          absolute: int | None = None) -> list[str]:
    """Queries ordonnées pour un épisode : SxxEyy du titre principal d'abord,
    puis variantes (S1E2, numéro absolu), puis SxxEyy des titres alternatifs."""
    titles = [title] + [t for t in (alt_titles or []) if t and t.strip() and t.strip() != title.strip()]
    queries: list[str] = []
    primary = title.strip()
    if primary:
        queries.append(f"{primary} S{season:02d}E{episode:02d}")  # toujours en premier
        queries.append(f"{primary} S{season}E{episode}")          # sans zéros : S1E2
        if absolute and absolute != episode:
            queries.append(f"{primary} - {absolute}")             # numérotation absolue (anime)
            queries.append(f"{primary} E{absolute}")
    for t in titles[1:]:
        t = t.strip()
        queries.append(f"{t} S{season:02d}E{episode:02d}")
    # dédoublon en conservant l'ordre
    seen: set[str] = set()
    out: list[str] = []
    for q in queries:
        if q not in seen:
            seen.add(q)
            out.append(q)
    return out
