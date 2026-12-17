"""Recherche et telechargement des sous-titres via subliminal (OpenSubtitles et sources legales).

Nouveau flux (2026-12-17) : plus de selection automatique. `search_subtitles`
LISTE les candidats trouves (sans telecharger) ; l'UI les presente tries par
pertinence et l'utilisateur choisit ; `download_chosen` telecharge ensuite UN
sous-titre.
"""

from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)


def subtitle_search_name(extra: dict) -> str | None:
    """Nom de recherche propre pour les sous-titres, construit depuis le contexte
    de la fiche :
    - episode : 'Serie S02E02' (la numérotation absolue du titre de torrent est
      souvent fausse, ex. « - 27 » lu S01E27) ;
    - film : 'Titre 2021' (titre + année de la fiche) — le titre brut du torrent
      peut designer une toute autre oeuvre et rameuter des sous-titres hors sujet.
    None si aucun titre de fiche -> on retombe sur le titre du stream."""
    extra = extra or {}
    title = str(extra.get("series_title") or extra.get("show_title") or extra.get("title") or "")
    season = extra.get("season")
    episode = extra.get("episode")
    if title and season is not None and episode is not None:
        return f"{title} S{int(season):02d}E{int(episode):02d}"
    if title:
        year = extra.get("year")
        if year is None:
            rd = str(extra.get("release_date") or extra.get("first_air_date") or "")
            year = rd[:4] if len(rd) >= 4 and rd[:4].isdigit() else None
        try:
            year = int(year) if year is not None else None
        except (TypeError, ValueError):
            year = None
        return f"{title} {year}" if year else title
    return None


def resolve_languages(chosen: str | None, primary: str, fallback: str) -> list[str]:
    """Langues de sous-titres effectives pour un lancement.

    chosen=None  -> pas de dialogue : [primary, fallback] (settings), dédupliqués ;
    chosen="fr"  -> choix du dialogue, fallback en second : ["fr", fallback] ;
    chosen=""    -> « Sans sous-titres » choisi explicitement : [] (RIEN télécharger,
      même si un setting de langue est configuré)."""
    if chosen == "":
        return []
    return [c for c in dict.fromkeys([chosen or primary, fallback]) if c]


def _lang_objs(languages: list[str]):
    try:
        from babelfish import Language
    except ImportError:
        from subliminal import Language
    return {Language.fromietf(code) for code in languages if code}


def sort_candidates(found: list, languages: list[str] | None = None) -> list:
    """Trie les sous-titres trouvés par score décroissant (pertinence).
    Si `languages` est donné, ne garde que les candidats dans ces langues
    (on ne propose jamais une langue non demandée)."""
    if languages:
        wanted = {lang.alpha2 for lang in _lang_objs(languages)}
        found = [
            s for s in found
            if getattr(s, "language", None) is not None and s.language.alpha2 in wanted
        ]
    return sorted(found, key=lambda s: getattr(s, "score", 0) or 0, reverse=True)


def _configure_subliminal(cache_dir: Path, opensubtitles_username: str, opensubtitles_password: str) -> None:
    """Configure le cache + le provider OpenSubtitles si des identifiants sont donnés."""
    import subliminal

    if not subliminal.region.is_configured:
        try:
            subliminal.region.configure(
                "dogpile.cache.dbm",
                {"arguments": {"filename": str(cache_dir / ".subliminal_cache.db")}},
                replace_existing_backend=True,
            )
        except Exception:
            pass  # le backend mémoire par défaut suffit
    if opensubtitles_username and opensubtitles_password:
        subliminal.region.configure(
            "opensubtitles",
            {"username": opensubtitles_username, "password": opensubtitles_password},
        )


def search_subtitles(
    video_name: str,
    languages: list[str],
    cache_dir: Path,
    opensubtitles_username: str = "",
    opensubtitles_password: str = "",
    search_name: str | None = None,
) -> list:
    """Liste les sous-titres disponibles pour video_name SANS les télécharger.

    Retourne les candidats (objets subliminal Subtitle : language, score,
    provider_name, hearing_impaired, id...) triés par pertinence, filtrés sur
    `languages`. Essaie `search_name` (nom propre depuis la fiche, ex. SxxEyy)
    d'abord, puis le titre brut du torrent en fallback.
    """
    try:
        import subliminal
        from subliminal import Video, compute_score
        from subliminal.core import list_subtitles
    except ImportError:
        log.warning("subliminal non installe : sous-titres desactives")
        return []

    import time as _time

    lang_objs = _lang_objs(languages)
    if not lang_objs:
        return []
    _t0 = _time.monotonic()
    log.info("sub: recherche (list) pour video_name=%r search_name=%r langues=%s",
             video_name, search_name, languages)
    cache_dir.mkdir(parents=True, exist_ok=True)
    _configure_subliminal(cache_dir, opensubtitles_username, opensubtitles_password)

    is_file = Path(video_name).is_file()
    candidate_names: list = []
    if not is_file:
        for n in (search_name, video_name):
            if n and n not in candidate_names:
                candidate_names.append(n)

    found: list = []
    for name in candidate_names or [None]:
        try:
            if is_file:
                from subliminal import scan_video

                video = scan_video(str(Path(video_name)))
            else:
                video = Video.fromname(name)
        except Exception as exc:
            log.warning("sub: scan de %r a echoue: %s", name or video_name, exc)
            continue
        if video is None:
            log.warning("sub: Video.fromname a retourne None pour %r", name)
            continue
        try:
            result = list_subtitles({video}, lang_objs)
        except Exception as exc:
            log.warning("sub: list_subtitles echoue pour %r: %s", name or video_name, exc)
            continue
        raw = list(result.get(video) or [])
        # list_subtitles ne calcule PAS le score (reste à 0) : on le calcule ici
        # via compute_score(sub, video), comme download_best_subtitles en interne.
        for _s in raw:
            if not getattr(_s, "score", 0):
                try:
                    _s.score = compute_score(_s, video)
                except Exception as exc:
                    log.debug("sub: compute_score echoue pour id=%s: %s", getattr(_s, "id", None), exc)
        log.info("sub: %d candidat(s) brut(s) en %.1fs pour %r",
                 len(raw), _time.monotonic() - _t0, name or video_name)
        if raw:
            found = raw
            break
        log.info("sub: rien trouve avec %r, on reessaie avec le nom suivant", name)

    out = sort_candidates(found, languages)
    log.info("sub: %d candidat(s) retenu(s) apres filtre langues + tri pour video_name=%r",
             len(out), video_name)
    for _s in out:
        log.debug("sub:   - lang=%s score=%s provider=%s hi=%s id=%s",
                  getattr(getattr(_s, "language", None), "alpha2", None), getattr(_s, "score", None),
                  getattr(_s, "provider_name", None), getattr(_s, "hearing_impaired", None), getattr(_s, "id", None))
    return out


def download_chosen(subtitle, video_name: str, cache_dir: Path) -> Path | None:
    """Télécharge UN sous-titre choisi par l'utilisateur et l'écrit en .srt.

    Retourne le chemin du fichier .srt, ou None en cas d'échec."""
    try:
        from subliminal.core import download_subtitles
    except ImportError:
        log.warning("subliminal non installe : sous-titres desactives")
        return None

    import time as _time

    _t0 = _time.monotonic()
    lang = getattr(getattr(subtitle, "language", None), "alpha2", "?")
    log.info("sub: telechargement du sous-titre choisi lang=%s score=%s provider=%s pour %r",
             lang, getattr(subtitle, "score", None), getattr(subtitle, "provider_name", None), video_name)
    cache_dir.mkdir(parents=True, exist_ok=True)
    try:
        download_subtitles([subtitle])
    except Exception as exc:
        log.warning("sub: telechargement echoue pour %r: %s", video_name, exc)
        return None
    try:
        target = cache_dir / f"{Path(video_name).stem}.{lang}.srt"
        content = getattr(subtitle, "content", None)
        if content is None and hasattr(subtitle, "save"):
            subtitle.save(target, encoding="utf-8")
        elif isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(str(content), encoding="utf-8")
        log.info("sub: ecrit %s (%d octets) en %.1fs", target, target.stat().st_size, _time.monotonic() - _t0)
        return target
    except Exception as exc:
        log.warning("sub: sauvegarde du sous-titre echouee: %s", exc)
        return None
