"""Point d'entree de l'application Qt."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from .config import Settings, default_config_dir, load_settings, save_settings
from .daemon.client import ElementumClient
from .daemon.manager import DaemonManager
from .player import Player
from .ui.main_window import MainWindow

log = logging.getLogger(__name__)


def ensure_daemon_binary(settings: Settings) -> None:
    """Verifie/installe/maj le binaire Elementum automatiquement si demande."""
    if not settings.auto_update_daemon:
        return
    try:
        from .updater import ensure_elementum

        install_dir = Path(settings.daemon_install_dir or default_config_dir() / "bin")
        settings.daemon_path = ensure_elementum(install_dir)
    except Exception as exc:
        log.warning("mise a jour auto du daemon echouee, repli sur %r: %s", settings.daemon_path, exc)


def build_app(settings: Settings) -> tuple[QApplication, MainWindow, DaemonManager]:
    qt_app = QApplication.instance() or QApplication(sys.argv)
    qt_app.setStyle("Fusion")
    from .ui.theme import stylesheet

    qt_app.setStyleSheet(stylesheet(settings.theme, settings.accent_color, settings.density, settings.tv_mode))

    client = ElementumClient(
        host=settings.daemon_host,
        port=settings.daemon_port,
        api_prefix=settings.api_prefix,
    )
    manager = DaemonManager(client, settings.daemon_path, settings.autostart_daemon)
    from .player import make_player

    player = make_player(settings.player_choice, settings.player_path)
    window = MainWindow(settings, client, player)
    return qt_app, window, manager


def main() -> int:
    settings = load_settings()
    ensure_daemon_binary(settings)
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
