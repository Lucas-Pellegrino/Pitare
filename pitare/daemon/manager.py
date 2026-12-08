"""Surveillance et lancement du daemon Elementum en arriere-plan.

Le daemon tourne en mode autonome (sans Kodi) grace a -configPath : il cree
son fichier de settings s'il manque. On force -localHost=127.0.0.1 (boucle
locale uniquement) et -localPort=<port du client> pour que l'app et le daemon
soient toujours d'accord sur le port. La sortie du daemon est journalisee.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path

from .client import DaemonError, ElementumClient


class DaemonManager:
    def __init__(
        self,
        client: ElementumClient,
        daemon_path: str = "elementum",
        autostart: bool = True,
        work_dir: Path | str | None = None,
    ) -> None:
        self.client = client
        self.daemon_path = daemon_path
        self.autostart = autostart
        self.work_dir = Path(work_dir) if work_dir else None
        self._process: subprocess.Popen | None = None
        self._log_file = None

    def is_running(self) -> bool:
        return self.client.ping()

    def _ensure_settings_file(self) -> Path:
        """Ecrit un settings.json minimal valide (settings-file-v1) s'il manque.

        Le daemon le cree aussi lui-meme, mais on le fait cote Pitare pour eviter
        les erreurs 'Could not get configurations' au 1er lancement.
        """
        import json
        import platform as _platform

        path = self.work_dir / "settings.json"
        # Marqueur d'un fichier complet : les chemins requis + un setting qui
        # n'existait que dans les defaults complets (sinon buffer_timeout=0 et
        # la lecture echoue instantanement).
        required = {"download_storage", "download_path", "torrents_path", "library_path", "buffer_timeout"}
        if path.exists():
            # Un fichier invalide (ex: genere par une ancienne version avec un
            # Settings incomplet) fait paniquer ou mal fonctionner le daemon :
            # on le detecte et on le regenere proprement.
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
                if existing.get("Version") == 1 and required <= set(existing.get("Settings") or {}):
                    return path
            except (OSError, json.JSONDecodeError, AttributeError):
                pass
            backup = path.with_suffix(".json.bak")
            try:
                path.rename(backup)
            except OSError:
                pass
        os_name = "windows" if sys.platform.startswith("win") else ("darwin" if sys.platform == "darwin" else "linux")
        for sub in ("downloads", "torrents", "library", "temp"):
            (self.work_dir / sub).mkdir(parents=True, exist_ok=True)
        # Defaults complets du settings.xml officiel de l'addon (sinon le daemon
        # logue "Setting 'buffer_timeout' not found" etc. et prend 0 : le
        # buffering echoue instantanement). On remplace juste les chemins.
        defaults_path = Path(__file__).resolve().parent / "elementum_default_settings.json"
        settings = json.loads(defaults_path.read_text(encoding="utf-8"))
        settings.update(
            {
                "download_path": str(self.work_dir / "downloads"),
                "torrents_path": str(self.work_dir / "torrents"),
                "library_path": str(self.work_dir / "library"),
            }
        )
        bundle = {
            "Version": 1,
            "Info": {
                "ID": "plugin.video.elementum",
                "Name": "Elementum",
                "Version": "0.2.0",
                "Path": "",
                "Profile": str(self.work_dir),
                "Home": str(self.work_dir),
                "TempPath": str(self.work_dir / "temp"),
            },
            "Platform": {"OS": os_name, "Arch": _platform.machine()},
            "Settings": settings,
            "Language": "en",
            "Region": "US",
        }
        path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
        return path

    def _args(self) -> list[str]:
        args = [self.daemon_path]
        if self.work_dir is not None:
            self.work_dir.mkdir(parents=True, exist_ok=True)
            args.append(f"-configPath={self._ensure_settings_file()}")
        args.append("-localHost=127.0.0.1")
        args.append(f"-localPort={self.client.port}")
        # Mode autonome rapide : pas de backup DB ni de synchro librairie au
        # premier demarrage (sinon le daemon met longtemps a repondre).
        args += ["-disableBackup", "-disableLibrarySync"]
        return args

    def ensure_running(self, wait_seconds: float = 30.0) -> bool:
        if self.is_running():
            return True
        if not self.autostart:
            return False
        binary = shutil.which(self.daemon_path) or self.daemon_path
        try:
            if self.work_dir is not None:
                self.work_dir.mkdir(parents=True, exist_ok=True)
                self._log_file = open(self.work_dir / "elementum.log", "ab")
                stdout = self._log_file
            else:
                stdout = subprocess.DEVNULL
            kwargs: dict = {}
            if sys.platform.startswith("win"):
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            self._process = subprocess.Popen(
                self._args(),
                stdout=stdout,
                stderr=subprocess.STDOUT,
                **kwargs,
            )
        except OSError:
            return False
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            if self.is_running():
                return True
            if self._process.poll() is not None:
                return False
            time.sleep(0.5)
        return False

    def stop(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self._process = None
        if self._log_file is not None:
            try:
                self._log_file.close()
            except Exception:
                pass
            self._log_file = None


def wait_for_daemon(client: ElementumClient, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if client.ping():
            return
        time.sleep(0.5)
    raise DaemonError(f"daemon Elementum indisponible sur {client.base_url}")
