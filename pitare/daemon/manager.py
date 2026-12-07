"""Surveillance et lancement du daemon Elementum en arriere-plan."""

from __future__ import annotations

import shutil
import subprocess
import time

from .client import DaemonError, ElementumClient


class DaemonManager:
    def __init__(self, client: ElementumClient, daemon_path: str = "elementum", autostart: bool = True) -> None:
        self.client = client
        self.daemon_path = daemon_path
        self.autostart = autostart
        self._process: subprocess.Popen | None = None

    def is_running(self) -> bool:
        return self.client.ping()

    def ensure_running(self, wait_seconds: float = 10.0) -> bool:
        if self.is_running():
            return True
        if not self.autostart:
            return False
        binary = shutil.which(self.daemon_path) or self.daemon_path
        try:
            self._process = subprocess.Popen(
                [binary],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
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


def wait_for_daemon(client: ElementumClient, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if client.ping():
            return
        time.sleep(0.5)
    raise DaemonError(f"daemon Elementum indisponible sur {client.base_url}")
