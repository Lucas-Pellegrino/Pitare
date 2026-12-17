"""Construction des requêtes de recherche torrents pour un épisode.

La requête SxxEyy est TOUJOURS incluse et en premier. On ajoute les variantes
sans zéro (S1E2), le numéro absolu (anime : "Titre - 27", "Titre E27") quand on
le connaît, et les titres alternatifs (anglais / natif) en dernier.
"""

from __future__ import annotations

import re


def clean_title(title: str) -> str:
    """Retire une fraction/partie finale du titre ('Ranma 1/2' -> 'Ranma',
    'Demon Slayer Part 2' -> 'Demon Slayer') : les trackers ne l'indexent pas
    toujours, et elle casse le matching des requêtes SxxEyy."""
    return re.sub(r"\s*(?:[1-9]/[2-9]|[\u00bd\u2153\u2154]|part\s*\d+)\s*$", "", title or "",
                  flags=re.IGNORECASE).strip()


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


# original_title/original_name = champs TMDB natifs ; title_english/title_native =
# lus en tolérance (ex. titre anglais injecté depuis la fiche TMDB lang=en)
_ALT_TITLE_KEYS = ("title_english", "title_native", "original_title", "original_name")


def alt_titles_for(title: str, *sources) -> list[str]:
    """Titres alternatifs dédoubliqués depuis des dicts (extra du média TMDB,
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
                          absolute: int | None = None,
                          anime: bool = False) -> list[str]:
    """Queries ordonnées pour un épisode : SxxEyy du titre principal d'abord,
    puis variantes (S1E2, numéro absolu), puis SxxEyy des titres alternatifs.
    anime=True : variantes en numérotation absolue ('Titre - 27', 'Titre E27',
    'Titre 27') pour CHAQUE titre, même quand absolute == episode (mono-saison)."""
    cleaned = clean_title(title)
    titles = [title]
    if cleaned and cleaned != title.strip():
        titles.append(cleaned)  # variante sans la fraction ('Ranma 1/2' -> 'Ranma')
    titles += [t for t in (alt_titles or []) if t and t.strip() and t.strip() != title.strip()]
    queries: list[str] = []
    primary = title.strip()
    if primary:
        queries.append(f"{primary} S{season:02d}E{episode:02d}")  # toujours en premier
        queries.append(f"{primary} S{season}E{episode}")          # sans zéros : S1E2
        if absolute and absolute != episode:
            queries.append(f"{primary} - {absolute}")             # numérotation absolue (anime)
            queries.append(f"{primary} E{absolute}")
        if anime and absolute is not None and absolute == episode:
            # anime mono-saison : absolute == episode est le cas courant et les
            # fansubs indexent 'Titre - 02' / 'Titre E02' / 'Titre 02'
            queries.append(f"{primary} - {absolute}")
            queries.append(f"{primary} E{absolute}")
            queries.append(f"{primary} {absolute:02d}")
    for t in titles[1:]:
        t = t.strip()
        queries.append(f"{t} S{season:02d}E{episode:02d}")
        if anime and absolute is not None:
            queries.append(f"{t} - {absolute}")
            queries.append(f"{t} E{absolute}")
            queries.append(f"{t} {absolute:02d}")
    # dédoublon en conservant l'ordre
    seen: set[str] = set()
    out: list[str] = []
    for q in queries:
        if q not in seen:
            seen.add(q)
            out.append(q)
    return out
