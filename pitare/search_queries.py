"""Construction des requêtes de recherche torrents pour un FILM.

Ordre : titre principal + année d'abord (ce que les trackers indexent le plus),
puis le titre seul, puis la variante ascii (sans accents) du titre principal,
puis chaque titre alternatif (original/anglais/natif) avec puis sans année.
Les trackers indexent le titre original/anglais et sans accents, pas le
titre localisé accentué.
"""

from __future__ import annotations

import re
import unicodedata


def fold_ascii(text: str) -> str:
    """Repli ascii + normalisation : minuscules, accents supprimés (NFKD), ponctuation -> espace."""
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text)
    no_accents = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", no_accents.lower()).strip()


def build_movie_queries(title: str, year: int | str | None = None,
                        alt_titles: list[str] | None = None) -> list[str]:
    """Queries ordonnées pour un film : 'Titre 2024', 'Titre', la variante ascii du
    titre principal ('Operation Kabul 2024'), puis pour chaque titre alternatif
    'Alt 2024' / 'Alt'. Dédupliquées, ordre conservé."""
    primary = (title or "").strip()
    if not primary:
        return []
    y = str(year).strip()[:4] if year else ""
    queries: list[str] = []
    queries.append(f"{primary} {y}" if y else primary)
    if y:
        queries.append(primary)  # titre seul en repli
    folded = fold_ascii(primary)
    if folded and folded != primary.lower():
        # variante sans accents, mots capitalisés : "Opération Kaboul" -> "Operation Kabul"
        folded_title = " ".join(w.capitalize() for w in folded.split())
        queries.append(f"{folded_title} {y}" if y else folded_title)
        if y:
            queries.append(folded_title)
    for t in (alt_titles or []):
        t = (t or "").strip()
        if not t or t == primary:
            continue
        queries.append(f"{t} {y}" if y else t)
        if y:
            queries.append(t)
    seen: set[str] = set()
    out: list[str] = []
    for q in queries:
        if q and q not in seen:
            seen.add(q)
            out.append(q)
    return out
