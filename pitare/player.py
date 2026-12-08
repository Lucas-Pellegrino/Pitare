"""Lancement et controle du lecteur externe (mpv) via son serveur IPC.

mpv est lance avec --input-ipc-server (socket Unix sous Linux, named pipe sous
Windows) : l'app peut alors piloter pause, seek, volume, sous-titres, etc.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile


class PlayerError(Exception):
    pass


def _default_ipc_path() -> str:
    if sys.platform.startswith("win"):
        return r"\\.\pipe\pitare-mpv"
    return os.path.join(tempfile.gettempdir(), "pitare-mpv.sock")


class Player:
    def __init__(self, player_path: str = "mpv", ipc_path: str | None = None) -> None:
        self.player_path = player_path
        self.ipc_path = ipc_path or _default_ipc_path()
        self._process: subprocess.Popen | None = None

    def play(self, stream_url: str, subtitle_path: str | None = None, start_percent: float | None = None) -> subprocess.Popen:
        self.stop()
        binary = shutil.which(self.player_path) or self.player_path
        args = [
            binary, stream_url,
            "--hwdec=auto",
            "--force-window=immediate",
            f"--input-ipc-server={self.ipc_path}",
        ]
        if subtitle_path:
            args.append(f"--sub-file={subtitle_path}")
        if start_percent:
            args.append(f"--start={start_percent:.1f}%")
        try:
            self._process = subprocess.Popen(args)
        except OSError as exc:
            raise PlayerError(f"impossible de lancer le lecteur '{self.player_path}': {exc}") from exc
        return self._process

    def _send(self, command: list) -> dict:
        payload = json.dumps({"command": command}) + "\n"
        if sys.platform.startswith("win"):
            import win32file  # type: ignore
            import pywintypes  # type: ignore

            try:
                win32file.CreateFile(self.ipc_path, win32file.GENERIC_WRITE, 0, None, win32file.OPEN_EXISTING, 0, None)
            except pywintypes.error as exc:
                raise PlayerError(f"mpv IPC indisponible: {exc}") from exc
            raise PlayerError("IPC Windows non gere dans cet environnement")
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

    def pause(self, value: bool = True) -> None:
        self._send(["set_property", "pause", value])

    def seek(self, percent: float) -> None:
        self._send(["seek", f"{percent:.1f}%", "absolute-percent"])

    def set_volume(self, volume: int) -> None:
        self._send(["set_property", "volume", max(0, min(100, volume))])

    def add_subtitle(self, path: str) -> None:
        self._send(["sub-add", path])

    def get_property(self, name: str):
        return self._send(["get_property", name]).get("data")

    def is_playing(self) -> bool:
        return self._process is not None and self._process.poll() is None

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
