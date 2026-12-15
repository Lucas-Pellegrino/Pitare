"""Surveillance et lancement du daemon Elementum en arriere-plan."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import time
from pathlib import Path

from .client import DaemonError, ElementumClient

log = logging.getLogger(__name__)


def default_daemon_log_path() -> Path:
    from ..config import default_config_dir

    return default_config_dir() / "daemon" / "elementum.log"


class DaemonManager:
    def __init__(
        self,
        client: ElementumClient,
        daemon_path: str = "elementum",
        autostart: bool = True,
        log_path: Path | None = None,
    ) -> None:
        self.client = client
        self.daemon_path = daemon_path
        self.autostart = autostart
        self.log_path = log_path or default_daemon_log_path()
        self._process: subprocess.Popen | None = None
        self._log_file = None

    def is_running(self) -> bool:
        return self.client.ping()

    def ensure_running(self, wait_seconds: float = 10.0) -> bool:
        if self.is_running():
            return True
        if not self.autostart:
            return False
        binary = shutil.which(self.daemon_path) or self.daemon_path
        if os.path.isfile(binary) and not os.access(binary, os.X_OK):
            log.error(
                "le binaire du daemon %r existe mais n'est pas executable "
                "(bit x manquant, ex. paquet .deb mal construit)",
                binary,
            )
            return False
        if not os.path.isfile(binary) and shutil.which(self.daemon_path) is None:
            log.error("binaire du daemon introuvable: %r (PATH=%r)", self.daemon_path, os.environ.get("PATH"))
            return False
        # Le journal du daemon va dans un fichier, jamais DEVNULL : c'est le
        # seul moyen de diagnostiquer un daemon qui demarre puis plante.
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log_file = self.log_path.open("ab")
        except OSError as exc:
            log.warning("journal daemon indisponible (%s), repli sur DEVNULL: %s", self.log_path, exc)
            self._log_file = None
        try:
            self._process = subprocess.Popen(
                [binary],
                stdout=self._log_file or subprocess.DEVNULL,
                stderr=subprocess.STDOUT if self._log_file else subprocess.DEVNULL,
            )
        except OSError as exc:
            log.error("echec du lancement du daemon %r: %s (journal: %s)", binary, exc, self.log_path)
            if self._log_file is not None:
                self._log_file.close()
                self._log_file = None
            return False
        finally:
            # Le fils a herite du descripteur : on peut fermer notre copie.
            if self._log_file is not None and self._process is not None:
                self._log_file.close()
                self._log_file = None
        log.info("daemon lance: %s (journal: %s)", binary, self.log_path)
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            if self.is_running():
                return True
            if self._process.poll() is not None:
                log.error(
                    "le daemon %s s'est arrete immediatement (code %s), voir %s",
                    binary, self._process.returncode, self.log_path,
                )
                return False
            time.sleep(0.5)
        log.error("le daemon %s ne repond pas sur %s apres %.0fs", binary, self.client.base_url, wait_seconds)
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
