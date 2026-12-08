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
    },
    "en": {
        "app.title": "Pitare",
        "nav.search": "Search",
        "nav.catalog": "Catalog",
        "nav.downloads": "Downloads",
        "nav.history": "History",
        "search.placeholder": "Search a title, a year, S01E02...",
        "search.button": "Search",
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
