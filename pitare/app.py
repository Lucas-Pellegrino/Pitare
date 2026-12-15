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


def _install_qt_message_handler() -> None:
    """Filtre le warning cosmétique 'Unknown property transition'.

    Il est emis par Qt quand le stylesheet du theme systeme (ex. Raspberry Pi
    OS) contient une propriete `transition` que Qt Widgets ne supporte pas :
    aucun impact fonctionnel, mais bruyant dans le terminal.
    """
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    def handler(mode, context, message):
        if "Unknown property" in message:
            return
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            print(message, file=sys.stderr)

    qInstallMessageHandler(handler)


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
    _install_qt_message_handler()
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
