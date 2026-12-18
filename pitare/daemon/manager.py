"""Surveillance et lancement du daemon Elementum en arriere-plan.

Le daemon tourne en mode autonome (sans Kodi) grace a -configPath : il cree
son fichier de settings s'il manque. On force -localHost=127.0.0.1 (boucle
locale uniquement) et -localPort=<port du client> pour que l'app et le daemon
soient toujours d'accord sur le port. La sortie du daemon est journalisee.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from ..player import sanitize_child_env
from .client import DaemonError, ElementumClient

log = logging.getLogger("pitare")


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

    def _expected_digest(self) -> str:
        """Digest des patches attendu (embarqué à l'exe via pitare/_buildinfo.py, généré
        par scripts/ensure_daemon.py). Vide en build dev -> on accepte tout daemon."""
        try:
            from .. import _buildinfo

            return getattr(_buildinfo, "EXPECTED_PATCHES_DIGEST", "")
        except Exception:
            return ""

    def _daemon_build_matches(self) -> bool:
        """Vrai si le daemon sur le port embarque nos patches (patch 0008 : GET
        /api/build_info -> patches_digest). Un daemon sans la route = trop ancien."""
        expected = self._expected_digest()
        if not expected:
            return True
        try:
            info = self.client.build_info()
        except DaemonError:
            return False
        return bool(info) and info.get("patches_digest") == expected

    def _clear_stale_lockfile(self) -> None:
        """Supprime un .lockfile dont le PID n'est plus vivant.

        Apres un arrêt brutal (kill, crash, smoke du rebuild), Elementum laisse
        un .lockfile avec un PID mort : son ensureSingleInstance tente alors
        d'ouvrir ce process, échoue (« OpenProcess: Access is denied ») et le
        daemon sort immédiatement sans écouter. On retire ce lock avant de
        relancer. Un lock avec un PID vivant est conservé (daemon déjà lancé).
        """
        if self.work_dir is None:
            return
        lock = self.work_dir / ".lockfile"
        try:
            raw = lock.read_text(encoding="ascii", errors="ignore").strip()
        except OSError:
            return  # pas de lock -> rien à faire
        if raw.isdigit() and (int(raw) == os.getpid() or self._pid_alive(int(raw))):
            return  # daemon (ou nous-même) vivant : on garde le lock
        try:
            lock.unlink()
            log.info("lockfile stale supprimé (%r) : %s", raw, lock)
        except OSError:
            pass

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        if sys.platform.startswith("win"):
            # Check natif via ctypes (OpenProcess) : AUCUN sous-processus -> pas de
            # fenêtre console (Powershell sans CREATE_NO_WINDOW en ouvrait une au
            # démarrage de l'app windowed) et pas de blocage de 1-2 s. Accès refusé
            # = process existant mais non interrogeable -> vivant par prudence
            # (on garde le lock), comme le défaut sûr de l'ancienne version.
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
            # PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = kernel32.OpenProcess(0x1000, False, pid)
            if handle:
                kernel32.CloseHandle(handle)
                return True
            return ctypes.get_last_error() == 5  # ERROR_ACCESS_DENIED -> existe
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def _port_daemon_pid_path(self) -> tuple[int, str] | None:
        """(pid, chemin du binaire) du process qui écoute sur le port du client (Windows)."""
        if not sys.platform.startswith("win"):
            return None
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 f"$c = Get-NetTCPConnection -LocalPort {self.client.port} -State Listen -ErrorAction SilentlyContinue; "
                 "if ($c) { $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue; "
                 "if ($p) { Write-Output ($c.OwningProcess.ToString() + '|' + $p.Path) } }"],
                capture_output=True, text=True, timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW,  # pas de console qui s'ouvre
            ).stdout.strip()
            if "|" not in out:
                return None
            pid_s, path = out.split("|", 1)
            return int(pid_s), path
        except Exception:
            return None

    def _stop_stale_daemon_on_port(self) -> bool:
        """Un daemon tourne sur le port avec un autre build (patches_digest différent) :
        on l'arrête s'il est NÔTRE (binaire extrait sous le répertoire de config de l'app),
        sinon (daemon géré par l'utilisateur) on le laisse et on avertit.
        Retourne True si le port a été libéré. Revue 2026-12-15, constat #14."""
        found = self._port_daemon_pid_path()
        if found is None:
            return False
        pid, path = found
        try:
            ours = self.work_dir is not None and str(Path(path).resolve()).startswith(
                str(Path(self.work_dir).resolve().parent))
        except OSError:
            ours = False
        if not ours:
            log.warning("daemon étranger sur %s (%s) : utilisé tel quel (build différent)",
                        self.client.base_url, path)
            return False
        log.warning("daemon obsolète sur %s (%s) : arrêté, remplacé par le binaire embarqué",
                    self.client.base_url, path)
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"Stop-Process -Id {pid} -Force -ErrorAction SilentlyContinue"],
            capture_output=True, timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW,  # pas de console qui s'ouvre
        )
        time.sleep(0.5)
        return not self.is_running()

    def ensure_running(self, wait_seconds: float = 30.0) -> bool:
        if self.is_running():
            if self._daemon_build_matches():
                return True
            # daemon présent mais build différent : on ne le réutilise pas aveuglément
            self._stop_stale_daemon_on_port()
            if self.is_running():
                return True  # daemon étranger : on l'utilise tel quel (averti dans les logs)
        if not self.autostart:
            return False
        binary = shutil.which(self.daemon_path) or self.daemon_path
        try:
            if self.work_dir is not None:
                self.work_dir.mkdir(parents=True, exist_ok=True)
                self._clear_stale_lockfile()  # lock d'un arrêt brutal -> sinon le daemon sort sans écouter
                self._log_file = open(self.work_dir / "elementum.log", "ab")
                stdout = self._log_file
            else:
                stdout = subprocess.DEVNULL
            kwargs: dict = {}
            if sys.platform.startswith("win"):
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            self._process = subprocess.Popen(
                self._args(),
                env=sanitize_child_env(),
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
        # Windows terminate() = TerminateProcess : aucun defer Go ne supprime le
        # .lockfile. On le retire ici après la mort du process ; un daemon externe
        # vivant garde son lock grâce au garde-fou _pid_alive.
        self._clear_stale_lockfile()


def wait_for_daemon(client: ElementumClient, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if client.ping():
            return
        time.sleep(0.5)
    raise DaemonError(f"daemon Elementum indisponible sur {client.base_url}")
