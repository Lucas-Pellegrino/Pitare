"""Lancement du lecteur externe (mpv par defaut) avec l'URL du flux LT2http."""

from __future__ import annotations

import shutil
import subprocess


class PlayerError(Exception):
    pass


class Player:
    def __init__(self, player_path: str = "mpv") -> None:
        self.player_path = player_path
        self._process: subprocess.Popen | None = None

    def play(self, stream_url: str, subtitle_path: str | None = None) -> subprocess.Popen:
        self.stop()
        binary = shutil.which(self.player_path) or self.player_path
        args = [binary, stream_url, "--hwdec=auto", "--force-window=immediate"]
        if subtitle_path:
            args.append(f"--sub-file={subtitle_path}")
        try:
            self._process = subprocess.Popen(args)
        except OSError as exc:
            raise PlayerError(f"impossible de lancer le lecteur '{self.player_path}': {exc}") from exc
        return self._process

    def is_playing(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def stop(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self._process = None
