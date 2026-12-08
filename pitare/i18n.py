"""Internationalisation minimale (FR par defaut, EN disponible)."""

STRINGS = {
    "fr": {
        "app.title": "Pitare",
        "nav.search": "Recherche",
        "nav.catalog": "Catalogue",
        "nav.downloads": "Telechargements",
        "nav.history": "Historique",
        "search.placeholder": "Rechercher un titre, une annee, S01E02...",
        "search.button": "Rechercher",
        "search.mode.tmdb": "TMDB",
        "search.mode.providers": "Providers",
        "search.raw.warning": "Recherche brute sur les providers configurés (contenu libre de droits uniquement). Les résultats dépendent de ce que les providers indexent.",
        "filter.type": "Type",
        "filter.quality": "Qualite",
        "filter.sort": "Tri",
        "empty": "Lancez une recherche pour afficher les resultats.",
        "play": "Lecture",
        "queue.add": "File d'attente",
        "favorite.add": "Favori",
        "favorite.remove": "Retirer des favoris",
        "copy.magnet": "Copier le magnet",
        "details": "Details",
        "resume": "Reprendre",
        "watched.mark": "Marquer vu",
        "daemon.online": "daemon en ligne",
        "daemon.offline": "daemon hors ligne",
        "stop": "Arreter",
        "download.done": "Telechargement termine",
        "download.started": "Telechargement demarre",
        "panel.back": "Retour",
        "panel.empty": "Selectionnez un media",
        "panel.loading": "Chargement…",
        "panel.error": "Erreur",
        "panel.retry": "Reessayer",
        "panel.streams": "Streams",
        "detail.back": "Retour aux resultats",
        "detail.seasons": "Saisons",
        "detail.episodes": "Episodes",
        "catalog.list": "Liste :",
        "catalog.loading": "Chargement du catalogue...",
        "catalog.error": "Erreur daemon : {exc}",
        "catalog.count": "{n} titres",
        "search.empty_results": "Aucun resultat.",
        "search.running": "Recherche en cours...",
        "search.count": "{n} resultat(s)",
    },
    "en": {
        "app.title": "Pitare",
        "nav.search": "Search",
        "nav.catalog": "Catalog",
        "nav.downloads": "Downloads",
        "nav.history": "History",
        "search.placeholder": "Search a title, a year, S01E02...",
        "search.button": "Search",
        "search.mode.tmdb": "TMDB",
        "search.mode.providers": "Providers",
        "search.raw.warning": "Raw search on the configured providers (free/libre content only). Results depend on what the providers index.",
        "filter.type": "Type",
        "filter.quality": "Quality",
        "filter.sort": "Sort",
        "empty": "Run a search to see results.",
        "play": "Play",
        "queue.add": "Queue",
        "favorite.add": "Favorite",
        "favorite.remove": "Remove favorite",
        "copy.magnet": "Copy magnet",
        "details": "Details",
        "resume": "Resume",
        "watched.mark": "Mark watched",
        "daemon.online": "daemon online",
        "daemon.offline": "daemon offline",
        "stop": "Stop",
        "download.done": "Download complete",
        "download.started": "Download started",
        "panel.back": "Back",
        "panel.empty": "Select a media",
        "panel.loading": "Loading…",
        "panel.error": "Error",
        "panel.retry": "Retry",
        "panel.streams": "Streams",
        "detail.back": "Back to results",
        "detail.seasons": "Seasons",
        "detail.episodes": "Episodes",
        "catalog.list": "List:",
        "catalog.loading": "Loading catalog...",
        "catalog.error": "Daemon error: {exc}",
        "catalog.count": "{n} titles",
        "search.empty_results": "No results.",
        "search.running": "Searching...",
        "search.count": "{n} result(s)",
    },
}

_current = "fr"


def set_language(lang: str) -> None:
    global _current
    _current = lang if lang in STRINGS else "fr"


def get_language() -> str:
    return _current


def tr(key: str) -> str:
    return STRINGS.get(_current, STRINGS["fr"]).get(key, STRINGS["fr"].get(key, key))
