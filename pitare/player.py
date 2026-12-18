"""Lancement et controle du lecteur externe (mpv) via son serveur IPC.

mpv est lance avec --input-ipc-server (socket Unix sous Linux, named pipe sous
Windows) : l'app peut alors piloter pause, seek, volume, sous-titres, etc.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

IPC_TIMEOUT_MS = 3000  # même borne que le socket Unix (3 s)


class PlayerError(Exception):
    pass


def _default_ipc_path() -> str:
    if sys.platform.startswith("win"):
        return r"\\.\pipe\pitare-mpv"
    return os.path.join(tempfile.gettempdir(), "pitare-mpv.sock")


def default_player_log_path() -> Path:
    from .config import default_config_dir

    return default_config_dir() / "player.log"


def _hwdec_flag() -> str:
    # Sur ARM (Raspberry Pi), --hwdec=auto tente vulkan/CUDA/VDPAU et
    # echoue bruyamment avant de retomber en software ; auto-safe va
    # directement au decodeur utilisable.
    machine = platform.machine().lower()
    if machine in ("aarch64", "arm64", "armv7l", "armv6l"):
        return "--hwdec=auto-safe"
    return "--hwdec=auto"


def sanitize_child_env() -> dict:
    """Env herite par les processus externes, nettoye des libs embarquees de Pitare.

    Le binaire PyInstaller (onefile) exporte LD_LIBRARY_PATH vers son dossier
    _MEIxxx, qui contient des libs embarquees (ex. une vieille
    libfontconfig) : un mpv lance depuis l'app en herite et plante avec
    'symbol lookup error: libpangoft2 ... FcConfigSetDefaultSubstitute'.
    On retire ces entrees ; le reste de l'env utilisateur est preserve.
    """
    env = dict(os.environ)
    for var in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "DYLD_FALLBACK_LIBRARY_PATH"):
        value = env.get(var)
        if not value:
            continue
        kept = [p for p in value.split(os.pathsep) if p and "_MEI" not in p]
        if kept:
            env[var] = os.pathsep.join(kept)
        else:
            env.pop(var, None)
    preload = env.get("LD_PRELOAD")
    if preload:
        kept = [p for p in preload.split() if p and "_MEI" not in p]
        if kept:
            env["LD_PRELOAD"] = " ".join(kept)
        else:
            env.pop("LD_PRELOAD", None)
    return env


class Player:
    supports_resume_preheat = True

    def __init__(self, player_path: str = "mpv", ipc_path: str | None = None,
                 log_path: Path | None = None) -> None:
        self.player_path = player_path
        self.ipc_path = ipc_path or _default_ipc_path()
        self.log_path = log_path or default_player_log_path()
        self._process: subprocess.Popen | None = None
        self._log_file = None

    def _resolve_binary(self) -> str:
        found = shutil.which(self.player_path)
        if found:
            return found
        if os.path.sep in self.player_path:
            return self.player_path  # chemin explicite : Popen levera l'erreur OS
        raise PlayerError(
            f"lecteur '{self.player_path}' introuvable dans le PATH "
            "(installez mpv, ex. 'sudo apt install mpv')"
        )

    def play(self, stream_url: str, subtitle_path: str | None = None, start_percent: float | None = None,
             subtitle_lang: str | None = None, start_paused: bool = False) -> subprocess.Popen:
        self.stop()
        binary = self._resolve_binary()
        args = [
            binary, stream_url,
            _hwdec_flag(),
            "--force-window=immediate",
            f"--input-ipc-server={self.ipc_path}",
        ]
        if start_paused:
            args.append("--pause")
        if subtitle_path:
            args.append(f"--sub-file={subtitle_path}")
        if subtitle_lang:
            # mpv selectionne automatiquement la piste de sous-titres de cette langue
            args.append(f"--slang={subtitle_lang}")
        if start_percent:
            args.append(f"--start={start_percent:.1f}%")
        # Sortie mpv dans un fichier : quand Pitare est lance depuis le
        # .desktop (sans terminal), un mpv qui plante est sinon invisible.
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log_file = self.log_path.open("ab")
        except OSError as exc:
            log.warning("journal lecteur indisponible (%s): %s", self.log_path, exc)
            self._log_file = None
        try:
            self._process = subprocess.Popen(
                args,
                env=sanitize_child_env(),
                stdout=self._log_file or subprocess.DEVNULL,
                stderr=subprocess.STDOUT if self._log_file else subprocess.DEVNULL,
            )
        except OSError as exc:
            if self._log_file is not None:
                self._log_file.close()
                self._log_file = None
            raise PlayerError(f"impossible de lancer le lecteur '{self.player_path}': {exc}") from exc
        finally:
            # Le fils a herite du descripteur : on peut fermer notre copie.
            if self._log_file is not None and self._process is not None:
                self._log_file.close()
                self._log_file = None
        log.info("lecteur lance: %s (journal: %s)", " ".join(args), self.log_path)
        return self._process

    def _send(self, command: list) -> dict:
        payload = json.dumps({"command": command}) + "\n"
        if sys.platform.startswith("win"):
            return self._send_win(payload)
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(3)
                sock.connect(self.ipc_path)
                sock.sendall(payload.encode())
                data = b""
                while b"\n" not in data:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    data += chunk
            return json.loads(data.split(b"\n")[0]) if data else {}
        except (OSError, json.JSONDecodeError) as exc:
            raise PlayerError(f"commande mpv echouee: {exc}") from exc

    def _send_win(self, payload: str) -> dict:
        """Commande JSON sur le named pipe mpv, avec timeout sur chaque I/O.

        Un handle synchrone peut rester bloqué indéfiniment dans ReadFile/WriteFile
        si mpv ne répond plus (constat reproductible 2026-12-18). Le mode overlapped
        permet WaitForSingleObject + CancelIoEx, comme le settimeout(3) du chemin Unix.
        """
        import ctypes
        from ctypes import wintypes

        class OVERLAPPED(ctypes.Structure):
            _fields_ = [
                ("Internal", ctypes.c_size_t),
                ("InternalHigh", ctypes.c_size_t),
                ("Offset", wintypes.DWORD),
                ("OffsetHigh", wintypes.DWORD),
                ("hEvent", wintypes.HANDLE),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.WaitNamedPipeW.restype = wintypes.BOOL
        kernel32.WaitNamedPipeW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
        kernel32.CreateFileW.restype = wintypes.HANDLE
        kernel32.CreateFileW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
            wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
        ]
        kernel32.CreateEventW.restype = wintypes.HANDLE
        kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.CancelIoEx.restype = wintypes.BOOL
        kernel32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(OVERLAPPED)]
        kernel32.GetOverlappedResult.restype = wintypes.BOOL
        kernel32.GetOverlappedResult.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(OVERLAPPED),
            ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
        ]
        kernel32.WriteFile.restype = wintypes.BOOL
        kernel32.WriteFile.argtypes = [
            wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(OVERLAPPED),
        ]
        kernel32.ReadFile.restype = wintypes.BOOL
        kernel32.ReadFile.argtypes = [
            wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(OVERLAPPED),
        ]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        if not kernel32.WaitNamedPipeW(self.ipc_path, IPC_TIMEOUT_MS):
            err = ctypes.get_last_error()
            if err == 121:  # ERROR_SEM_TIMEOUT
                raise PlayerError(f"mpv IPC timeout après {IPC_TIMEOUT_MS} ms (pipe {self.ipc_path})")
            raise PlayerError(f"mpv IPC indisponible (pipe {self.ipc_path}, erreur {err})")
        # GENERIC_READ | GENERIC_WRITE, OPEN_EXISTING, FILE_FLAG_OVERLAPPED.
        handle = kernel32.CreateFileW(
            self.ipc_path, 0x80000000 | 0x40000000, 0, None, 3, 0x40000000, None,
        )
        if handle in (None, 0, ctypes.c_void_p(-1).value):
            raise PlayerError(f"mpv IPC indisponible (pipe {self.ipc_path}, erreur {ctypes.get_last_error()})")

        def run_io(func, buffer, size: int, label: str) -> int:
            event = kernel32.CreateEventW(None, True, False, None)
            if not event:
                raise PlayerError(f"{label} sur le pipe mpv: CreateEventW erreur {ctypes.get_last_error()}")
            overlapped = OVERLAPPED()
            overlapped.hEvent = event
            done = wintypes.DWORD(0)
            try:
                ok = func(handle, buffer, size, ctypes.byref(done), ctypes.byref(overlapped))
                if not ok:
                    err = ctypes.get_last_error()
                    if err != 997:  # ERROR_IO_PENDING
                        raise PlayerError(f"{label} sur le pipe mpv echouee (erreur {err})")
                    wait = kernel32.WaitForSingleObject(event, IPC_TIMEOUT_MS)
                    if wait != 0:  # WAIT_OBJECT_0
                        # L'OVERLAPPED doit rester valide jusqu'à la fin réelle de l'I/O.
                        kernel32.CancelIoEx(handle, ctypes.byref(overlapped))
                        kernel32.GetOverlappedResult(
                            handle, ctypes.byref(overlapped), ctypes.byref(done), True,
                        )
                        if wait == 258:  # WAIT_TIMEOUT
                            raise PlayerError(f"{label} sur le pipe mpv: timeout après {IPC_TIMEOUT_MS} ms")
                        raise PlayerError(f"{label} sur le pipe mpv echouee (wait={wait})")
                # Requis aussi quand func retourne TRUE inline : le compteur direct
                # n'est pas fiable pour une I/O overlapped (doc Microsoft ReadFile/WriteFile).
                if not kernel32.GetOverlappedResult(
                    handle, ctypes.byref(overlapped), ctypes.byref(done), False,
                ):
                    raise PlayerError(f"{label} sur le pipe mpv echouee (erreur {ctypes.get_last_error()})")
                return done.value
            finally:
                kernel32.CloseHandle(event)

        try:
            data = payload.encode()
            run_io(kernel32.WriteFile, data, len(data), "ecriture")
            buf = ctypes.create_string_buffer(65536)
            read = run_io(kernel32.ReadFile, buf, len(buf), "lecture")
            raw = buf.raw[:read]
        finally:
            kernel32.CloseHandle(handle)
        line = raw.split(b"\n")[0] if raw else b""
        return json.loads(line) if line else {}

    def pause(self, value: bool = True) -> None:
        self._send(["set_property", "pause", value])

    def seek(self, percent: float) -> None:
        self._send(["seek", f"{percent:.1f}%", "absolute-percent"])

    def set_volume(self, volume: int) -> None:
        self._send(["set_property", "volume", max(0, min(100, volume))])

    def set_speed(self, speed: float) -> None:
        self._send(["set_property", "speed", float(speed)])

    def toggle_fullscreen(self) -> None:
        self._send(["cycle", "fullscreen"])

    def add_subtitle(self, path: str) -> None:
        self._send(["sub-add", path])

    def get_property(self, name: str):
        return self._send(["get_property", name]).get("data")

    def is_playing(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def exit_code(self) -> int | None:
        """Code de retour si le lecteur s'est deja arrete, None sinon."""
        if self._process is None:
            return None
        return self._process.poll()

    def log_tail(self, max_bytes: int = 2000) -> str:
        """Fin du journal mpv, pour expliquer un crash au lancement."""
        try:
            data = self.log_path.read_bytes()
        except OSError:
            return ""
        return data[-max_bytes:].decode("utf-8", errors="replace").strip()

    def stop(self) -> None:
        if self._process is not None and self._process.poll() is None:
            try:
                self._send(["quit"])
            except PlayerError:
                pass
            try:
                self._process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._process.terminate()
                try:
                    self._process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self._process.kill()
        self._process = None


class VlcPlayer:
    """Lecteur VLC pilote via son interface RC (TCP)."""

    def __init__(self, player_path: str = "vlc", rc_port: int = 4212) -> None:
        self.player_path = player_path
        self.rc_port = rc_port
        self._process: subprocess.Popen | None = None

    def play(self, stream_url: str, subtitle_path: str | None = None, start_percent: float | None = None,
             subtitle_lang: str | None = None) -> subprocess.Popen:
        self.stop()
        binary = shutil.which(self.player_path) or self.player_path
        args = [
            binary,
            stream_url,
            "--extraintf", "rc",
            "--rc-host", "127.0.0.1",
            "--rc-port", str(self.rc_port),
            "--one-instance",
        ]
        if subtitle_path:
            args += ["--sub-file", subtitle_path]
        if subtitle_lang:
            args += ["--sub-language", subtitle_lang]  # VLC active la piste de cette langue
        if start_percent:
            args += ["--start-time", str(start_percent)]
        try:
            self._process = subprocess.Popen(args, env=sanitize_child_env(),
                                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            raise PlayerError(f"impossible de lancer VLC '{self.player_path}': {exc}") from exc
        return self._process

    def _send(self, command: str) -> None:
        try:
            with socket.create_connection(("127.0.0.1", self.rc_port), timeout=3) as sock:
                sock.sendall((command + "\n").encode())
                sock.settimeout(1)
                try:
                    sock.recv(256)
                except OSError:
                    pass
        except OSError as exc:
            raise PlayerError(f"commande VLC echouee: {exc}") from exc

    def pause(self, value: bool = True) -> None:
        self._send("pause")

    def seek(self, percent: float) -> None:
        self._send(f"seek {percent:.1f}%")

    def set_volume(self, volume: int) -> None:
        self._send(f"volume {int(max(0, min(100, volume)) * 512 / 100)}")

    def set_speed(self, speed: float) -> None:
        self._send(f"rate {float(speed):g}")

    def toggle_fullscreen(self) -> None:
        self._send("fullscreen")

    def add_subtitle(self, path: str) -> None:
        self._send(f"sub-file {path}")

    def get_property(self, name: str):
        return False if name == "pause" else None

    def is_playing(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def exit_code(self) -> int | None:
        """Code de retour VLC si le process est déjà arrêté, None sinon."""
        if self._process is None:
            return None
        return self._process.poll()

    def stop(self) -> None:
        if self._process is not None and self._process.poll() is None:
            try:
                self._send("quit")
            except PlayerError:
                pass
            try:
                self._process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._process.terminate()
                try:
                    self._process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self._process.kill()
        self._process = None


def available_players() -> list[str]:
    found = []
    for name in ("mpv", "vlc"):
        if shutil.which(name):
            found.append(name)
    return found


MPV_RELEASES_API = "https://api.github.com/repos/mpv-player/mpv/releases/latest"
# Repli epingle sur la release embarquee en local (le tag 'latest' n'existe pas
# sur le repo mpv : l'ancienne URL de repli 404 et a fait echouer le build CI mpv).
MPV_PORTABLE_URL = "https://github.com/mpv-player/mpv/releases/download/v0.42.0/mpv-v0.42.0-x86_64-w64-mingw32-full.zip"


def mpv_portable_url(session=None) -> str:
    """URL du zip mpv x86_64 'full' (mpv.exe + DLLs) de la derniere release.

    Le nom d'asset varie selon les releases (mpv-vX.Y.Z-x86_64-w64-mingw32-full.zip),
    on le resout via l'API GitHub ; repli sur l'URL epinglee (release connue).
    Utilise GITHUB_TOKEN si present (CI : evite la rate-limit 60/h des IPs shared).
    """
    import os

    import requests

    sess = session or requests.Session()
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        sess.headers["Authorization"] = f"Bearer {token}"
    try:
        resp = sess.get(MPV_RELEASES_API, timeout=15)
        if resp.status_code == 200:
            for asset in resp.json().get("assets", []):
                name = asset.get("name", "")
                if name.endswith(".zip") and "x86_64" in name and "full" in name:
                    return asset["browser_download_url"]
    except Exception:
        pass
    return MPV_PORTABLE_URL


def ensure_portable_mpv(install_dir: Path, session=None) -> str | None:
    """Windows : installe mpv portable (zip officiel mpv-x86_64) dans install_dir/mpv.

    Retourne le chemin de mpv.exe, ou None si la plateforme n'est pas Windows
    ou si le telechargement echoue (l'app repli alors sur VLC / mpv du PATH).
    """
    if not sys.platform.startswith("win"):
        return None
    dest_dir = Path(install_dir) / "mpv"
    exe = dest_dir / "mpv.exe"
    if exe.exists():
        return str(exe)
    import zipfile

    import requests

    sess = session or requests.Session()
    try:
        resp = sess.get(mpv_portable_url(sess), stream=True, timeout=300)
        if resp.status_code >= 400:
            return None
        import tempfile

        with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp:
            for chunk in resp.iter_content(chunk_size=1 << 20):
                tmp.write(chunk)
            zip_path = tmp.name
        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(zip_path) as zf:
                zf.extractall(dest_dir)
        finally:
            os.unlink(zip_path)
    except Exception:
        return None
    # le zip contient mpv.exe a la racine
    if exe.exists():
        return str(exe)
    for candidate in dest_dir.rglob("mpv.exe"):
        return str(candidate)
    return None


def make_player(choice: str = "auto", player_path: str = "mpv") -> Player | VlcPlayer:
    """choice: 'auto' | 'mpv' | 'vlc'. auto = mpv si dispo, sinon vlc."""
    if choice == "vlc":
        return VlcPlayer("vlc")
    if choice == "mpv":
        return Player(player_path or "mpv")
    if shutil.which("mpv"):
        return Player("mpv")
    if shutil.which("vlc"):
        return VlcPlayer("vlc")
    return Player(player_path or "mpv")
