"""Point d'entree de l'application Qt."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from .config import Settings, load_settings, save_settings
from .daemon.client import DaemonError, ElementumClient
from .daemon.manager import DaemonManager
from .player import Player
from .ui.main_window import MainWindow


def build_app(settings: Settings) -> tuple[QApplication, MainWindow, DaemonManager]:
    qt_app = QApplication.instance() or QApplication(sys.argv)
    if settings.theme == "light":
        qt_app.setStyle("Fusion")

    client = ElementumClient(
        host=settings.daemon_host,
        port=settings.daemon_port,
        api_prefix=settings.api_prefix,
    )
    manager = DaemonManager(client, settings.daemon_path, settings.autostart_daemon)
    player = Player(settings.player_path)
    window = MainWindow(settings, client, player)
    return qt_app, window, manager


def main() -> int:
    settings = load_settings()
    qt_app, window, manager = build_app(settings)

    if not manager.ensure_running():
        QMessageBox.warning(
            window,
            "Daemon Elementum absent",
            "Le daemon Elementum n'est pas joignable sur "
            f"{settings.daemon_host}:{settings.daemon_port} et n'a pas pu etre lance. "
            "Verifiez son installation ou desactivez le demarrage automatique.",
        )

    window.show()
    try:
        return qt_app.exec()
    finally:
        save_settings(settings)
        manager.stop()
