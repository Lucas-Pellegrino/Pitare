"""Telechargement automatique des sous-titres via subliminal (OpenSubtitles et sources legales)."""

from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)


def subtitle_search_name(extra: dict) -> str | None:
    """Nom de recherche propre pour les sous-titres d'un épisode, construit depuis
    le contexte de la fiche : 'Serie S02E02'. None si le contexte est incomplet
    (film, ou torrent brut sans fiche) -> on retombe sur le titre du stream."""
    extra = extra or {}
    series = str(extra.get("series_title") or "")
    season = extra.get("season")
    episode = extra.get("episode")
    if series and season is not None and episode is not None:
        return f"{series} S{int(season):02d}E{int(episode):02d}"
    return None


def pick_subtitle(found: list, languages: list[str]):
    """Choisit le sous-titre : meilleur score dans la langue prioritaire
    (languages[0]), sinon meilleur score parmi les langues demandees, dans
    l'ordre. Ne retombe jamais sur une langue non demandee."""
    if not found:
        return None
    try:
        from babelfish import Language
    except ImportError:
        from subliminal import Language
    wanted = [Language.fromietf(c) for c in languages if c]

    def _lang(s):
        return getattr(s, "language", None)

    def _score(s):
        return getattr(s, "score", 0) or 0

    for lang in wanted:  # ordre de priorite
        pool = [s for s in found if _lang(s) is not None and _lang(s).alpha2 == lang.alpha2]
        if pool:
            return max(pool, key=_score)
    return max(found, key=_score)


def download_subtitle(
    video_name: str,
    languages: list[str],
    cache_dir: Path,
    opensubtitles_username: str = "",
    opensubtitles_password: str = "",
    search_name: str | None = None,
) -> Path | None:
    """Telecharge le meilleur sous-titre disponible pour video_name.

    Retourne le chemin du fichier .srt telecharge, ou None si aucun sous-titre
    n'a ete trouve (la lecture se poursuit alors sans sous-titre).
    """
    try:
        import subliminal
        try:
            from babelfish import Language  # subliminal 2.x : Language vit dans babelfish
        except ImportError:
            from subliminal import Language  # ancien subliminal
    except ImportError:
        log.warning("subliminal non installe : sous-titres automatiques desactives")
        return None

    import time as _time

    _t0 = _time.monotonic()
    log.info("sub: recherche pour video_name=%r search_name=%r langues=%s", video_name, search_name, languages)
    cache_dir.mkdir(parents=True, exist_ok=True)
    # subliminal 2.x : le backend s'appelle "dogpile.cache.dbm" (ou .memory),
    # "dogpile.cache" seul ne se charge plus (PluginNotFound -> aucun sous-titre)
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

    from subliminal import Video, download_best_subtitles, scan_video

    # set et pas list : subliminal 2.8 fait `languages - {...}` en interne et
    # plante avec une list (TypeError: unsupported operand type(s) for -)
    lang_objs = {Language.fromietf(code) for code in languages if code}
    if not lang_objs:
        return None

    # noms de recherche essayes dans l'ordre : search_name propre (SxxEyy depuis la
    # fiche) d'abord, puis titre brut du torrent en fallback (OpenSubtitles indexe
    # parfois en numérotation absolue, que guessit lit S01E27)
    is_file = Path(video_name).is_file()
    candidate_names = []
    if not is_file:
        for n in (search_name, video_name):
            if n and n not in candidate_names:
                candidate_names.append(n)

    video = None
    found: list = []
    for name in candidate_names or [None]:
        try:
            if is_file:
                video = scan_video(str(Path(video_name)))  # fichier local : hash + nom (precision max)
            else:
                video = Video.fromname(name)
        except Exception as exc:
            log.warning("sub: scan de %r a echoue: %s", name or video_name, exc)
            continue
        if video is None:
            log.warning("sub: Video.fromname a retourne None pour %r", name)
            continue
        log.info("sub: video parsée type=%s title=%r season=%r episode=%r year=%r name=%r",
                 type(video).__name__, getattr(video, "title", None), getattr(video, "season", None),
                 getattr(video, "episode", None), getattr(video, "year", None), getattr(video, "name", None))
        try:
            # only_one=False : meilleur sous-titre PAR LANGUE, puis choix nous-memes
            # (only_one=True prenait le meilleur score global, souvent anglais, meme
            # quand le francais etait demande en priorite)
            subtitles = download_best_subtitles([video], lang_objs, only_one=False)
        except Exception as exc:
            log.warning("sub: recherche echouee pour %r: %s", name or video_name, exc)
            continue
        found = list(subtitles.get(video) or [])
        log.info("sub: %d sous-titre(s) trouve(s) en %.1fs pour %r", len(found), _time.monotonic() - _t0, name or video_name)
        for _s in found:
            log.debug("sub:   - lang=%s score=%s provider=%s hi=%s id=%s",
                      getattr(getattr(_s, "language", None), "alpha2", None), getattr(_s, "score", None),
                      getattr(_s, "provider_name", None), getattr(_s, "hearing_impaired", None), getattr(_s, "id", None))
        if found:
            break
        log.info("sub: rien trouve avec %r, on reessaie avec le nom suivant", name)

    if not found:
        log.info("sub: AUCUN sous-titre trouve pour video_name=%r search_name=%r", video_name, search_name)
        return None
    subtitle = pick_subtitle(found, languages)
    log.info("sub: choisi lang=%s score=%s provider=%s (priorite=%s)",
             getattr(subtitle.language, "alpha2", None), getattr(subtitle, "score", None),
             getattr(subtitle, "provider_name", None), languages)

    try:
        target = cache_dir / f"{Path(video_name).stem}.{subtitle.language}.srt"
        # subliminal 2.x : plus de subtitle.save() -> on ecrit subtitle.content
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
