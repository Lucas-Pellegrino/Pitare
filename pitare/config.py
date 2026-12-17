"""Gestion des parametres de l'application (fichier JSON, par plateforme)."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import MISSING, asdict, dataclass, field
from pathlib import Path

APP_NAME = "pitare"

# Plage du slider « Taille du texte » (Paramètres > Apparence), en %.
TEXT_SCALE_MIN = 80
TEXT_SCALE_MAX = 200


@dataclass
class Settings:
    daemon_host: str = "127.0.0.1"
    daemon_port: int = 65220
    api_prefix: str = ""
    daemon_path: str = "elementum"
    autostart_daemon: bool = True
    daemon_install_dir: str = ""
    torrent_cache_path: str = ""
    player_path: str = "mpv"
    player_choice: str = "auto"
    subtitle_language: str = "fr"
    subtitle_fallback_language: str = "en"
    ask_subtitle_language: bool = True  # demander la langue des sous-titres a chaque lecture
    auto_next_episode: bool = True  # lancer l'episode suivant a la fin d'un episode
    theme: str = "dark"
    accent_color: str = "#4F46E5"  # indigo Nocturne (blanc dessus 6.3:1, AA)
    density: str = "comfortable"
    tv_mode: bool = False
    text_scale: int = 100  # taille des textes en % (slider TEXT_SCALE_MIN..TEXT_SCALE_MAX)
    reduce_motion: bool = False  # accessibilité : désactive toutes les transitions/animations
    language: str = "fr"
    opensubtitles_username: str = ""
    opensubtitles_password: str = ""
    disabled_providers: list = field(default_factory=list)  # ids des providers legaux decoches
    window_geometry: str = ""  # saveGeometry en base64 (taille/position de la fenetre)
    sidebar_collapsed: bool = False  # sidebar en rail d'icônes (R12)
    recent_actions: list = field(default_factory=list)  # command palette : dernières actions [action, arg]
    recent_searches: list = field(default_factory=list)  # dernières requêtes de recherche (déjà dédup, max 8)
    win11_mica: bool = True  # Mica DWM (fond fenêtre translucide, actif seulement en win32 réel Win11)
    win11_frameless: bool = True  # titlebar custom + fenêtre frameless sur Windows (redémarrage requis)
    # Origines d'animation ajoutées au pool « anime » des listes TMDB (patch daemon 0006 :
    # with_keywords=210024 OR (genre 16 + with_origin_country=<ces codes>)). JP est déjà
    # couvert par le keyword ; défaut FR (anime français type Dreamland).
    anime_tmdb_origins: list = field(default_factory=lambda: ["FR"])
    # colonnes visibles de la grille de streams ; la colonne rang (6) n'y est jamais.
    # 2026-12-16 : plus de colonne "actions" (clic droit + double-clic), "seeders" par défaut
    streams_columns: list = field(default_factory=lambda: ["title", "episode", "quality", "size", "seeders", "source"])
    # colonnes visibles de la grille torrents de l'onglet recherche
    search_columns: list = field(default_factory=lambda: ["title", "quality", "size", "seeders", "source"])


def default_config_dir() -> Path:
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    return Path(base) / APP_NAME


def default_settings_path() -> Path:
    return default_config_dir() / "settings.json"


# Sous-dossiers du répertoire de config qui sont des caches régénérables, vidés par le
# bouton « Vider le cache » des paramètres. daemon/ (travail du daemon en cours), bin/
# (daemon extrait, bouton « purger » dédié), settings.json, library.json et les logs
# ne sont PAS des caches : ils sont conservés.
CACHE_SUBDIRS = ("thumbs", "anime", "subtitles")


def app_cache_size(config_dir: Path | None = None) -> int:
    """Taille totale en octets des caches régénérables de l'app sous `config_dir`."""
    root = config_dir or default_config_dir()
    total = 0
    for name in CACHE_SUBDIRS:
        d = root / name
        if d.is_dir():
            for f in d.rglob("*"):
                if f.is_file():
                    try:
                        total += f.stat().st_size
                    except OSError:
                        pass
    return total


def clear_app_cache(config_dir: Path | None = None) -> int:
    """Vide les caches régénérables (vignettes, pochettes anime, sous-titres) et renvoie
    le nombre d'octets libérés. Les fichiers verrouillés (ex. en cours d'écriture) sont
    ignorés, ainsi que les sous-dossiers qu'ils rendent non vides."""
    root = config_dir or default_config_dir()
    freed = 0
    for name in CACHE_SUBDIRS:
        d = root / name
        if not d.is_dir():
            continue
        for f in d.rglob("*"):
            if f.is_file():
                try:
                    freed += f.stat().st_size
                    f.unlink()
                except OSError:
                    pass
        subs = sorted((p for p in d.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True)
        for sub in subs:
            try:
                sub.rmdir()
            except OSError:
                pass
    return freed


def load_settings(path: Path | None = None) -> Settings:
    path = path or default_settings_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return Settings()
    if not isinstance(data, dict):
        return Settings()  # JSON valide mais pas un objet : défauts plutôt qu'un crash
    known = {f for f in Settings.__dataclass_fields__}
    values = {k: v for k, v in data.items() if k in known}
    # Migration : 7070 etait l'ancien port par defaut de Pitare (jamais un port
    # du daemon) ; on ramene sur le port natif d'Elementum.
    if values.get("daemon_port") == 7070:
        values["daemon_port"] = 65220
    # Validation de type : un champ avec un mauvais type retombe sur le défaut
    # (sinon crash au démarrage, ex. window_geometry: 123 -> .encode("ascii")).
    for name, f in Settings.__dataclass_fields__.items():
        if name not in values:
            continue
        if f.default is not MISSING:
            default = f.default
        elif f.default_factory is not MISSING:  # type: ignore[misc]
            default = f.default_factory()  # type: ignore[misc]
        else:
            continue
        if not isinstance(values[name], type(default)):
            if isinstance(default, bool) and isinstance(values[name], int):
                values[name] = bool(values[name])
            elif isinstance(default, int) and isinstance(values[name], str):
                try:
                    values[name] = int(values[name])
                except ValueError:
                    values.pop(name)
            else:
                values.pop(name)
    # Thème clair supprimé (2026-12-13) : dark est le seul thème — on normalise les
    # anciennes valeurs ("light") présentes dans les fichiers de config existants.
    if values.get("theme") != "dark":
        values["theme"] = "dark"
    # Taille du texte : clamp dans la plage du slider (valeur manuelle éditée à la main).
    if "text_scale" in values:
        values["text_scale"] = max(TEXT_SCALE_MIN, min(TEXT_SCALE_MAX, values["text_scale"]))
    try:
        return Settings(**values)
    except TypeError:
        return Settings()


def save_settings(settings: Settings, path: Path | None = None) -> Path:
    path = path or default_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(asdict(settings), indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)  # atomique : jamais de settings.json tronqué
    return path


RECENT_SEARCHES_MAX = 8


def record_search(settings: Settings, query: str, path: Path | None = None) -> None:
    """Enregistre une requête de recherche dans settings.recent_searches.

    Dédup (la requête remonte en tête), plafond RECENT_SEARCHES_MAX, persistance
    immédiate si `path` est fourni. Les requêtes vides/blanches sont ignorées.
    """
    q = (query or "").strip()
    if not q:
        return
    recents = [q] + [r for r in (settings.recent_searches or []) if r != q]
    settings.recent_searches = recents[:RECENT_SEARCHES_MAX]
    if path is not None:
        save_settings(settings, path)
