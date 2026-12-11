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

    try:
        path = Path(video_name)
        if path.is_file():
            # fichier local : hash + nom (precision max)
            video = scan_video(str(path))
        else:
            # titre de stream (pas de fichier) : recherche par nom parse (guessit :
            # reconnait SxxEyy, annee, resolution, release group...)
            # search_name (ex: "Serie S02E02" construit depuis la fiche) prioritaire :
            # le titre brut du torrent en numérotation absolue ("- 27") est lu S01E27
            # par guessit -> mauvais épisode côté sous-titres
            video = Video.fromname(search_name or video_name)
    except Exception as exc:
        log.warning("scan de %r a echoue: %s", video_name, exc)
        return None
    if video is None:
        return None

    # set et pas list : subliminal 2.8 fait `languages - {...}` en interne et
    # plante avec une list (TypeError: unsupported operand type(s) for -)
    lang_objs = {Language.fromietf(code) for code in languages if code}
    if not lang_objs:
        return None
    try:
        # only_one=False : meilleur sous-titre PAR LANGUE, puis choix nous-memes
        # (only_one=True prenait le meilleur score global, souvent anglais, meme
        # quand le francais etait demande en priorite)
        subtitles = download_best_subtitles([video], lang_objs, only_one=False)
    except Exception as exc:
        log.warning("recherche de sous-titres echouee pour %r: %s", video_name, exc)
        return None

    found = list(subtitles.get(video) or [])
    if not found:
        log.info("aucun sous-titre trouve pour %r", video_name)
        return None
    subtitle = pick_subtitle(found, languages)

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
        return target
    except Exception as exc:
        log.warning("sauvegarde du sous-titre echouee: %s", exc)
        return None
