"""Gestion des parametres de l'application (fichier JSON, par plateforme)."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_NAME = "pitare"


@dataclass
class Settings:
    daemon_host: str = "127.0.0.1"
    daemon_port: int = 65220
    api_prefix: str = ""
    daemon_path: str = "elementum"
    autostart_daemon: bool = True
    auto_update_daemon: bool = True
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
    language: str = "fr"
    opensubtitles_username: str = ""
    opensubtitles_password: str = ""
    extra_providers: list = field(default_factory=list)
    disabled_providers: list = field(default_factory=list)  # ids des providers legaux decoches
    window_geometry: str = ""  # saveGeometry en base64 (taille/position de la fenetre)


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


def load_settings(path: Path | None = None) -> Settings:
    path = path or default_settings_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return Settings()
    known = {f for f in Settings.__dataclass_fields__}
    values = {k: v for k, v in data.items() if k in known}
    # Migration : 7070 etait l'ancien port par defaut de Pitare (jamais un port
    # du daemon) ; on ramene sur le port natif d'Elementum.
    if values.get("daemon_port") == 7070:
        values["daemon_port"] = 65220
    return Settings(**values)


def save_settings(settings: Settings, path: Path | None = None) -> Path:
    path = path or default_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(settings), indent=2, ensure_ascii=False), encoding="utf-8")
    return path
