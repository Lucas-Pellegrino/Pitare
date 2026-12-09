"""Point d'entree de l'application Qt."""

from __future__ import annotations

import logging
import shutil
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from .config import Settings, default_config_dir, load_settings, save_settings
from .daemon.client import ElementumClient
from .daemon.manager import DaemonManager
from .player import Player
from .resources import bundled_resource
from .ui.main_window import MainWindow

log = logging.getLogger(__name__)


def _bundled_daemon() -> str | None:
    return bundled_resource("elementum.exe" if sys.platform.startswith("win") else "elementum")


def ensure_daemon_binary(settings: Settings) -> None:
    """Verifie/installe/maj le binaire Elementum automatiquement si demande.

    En binaire gele, si la mise a jour echoue (hors ligne, etc.) ou est
    desactivee, on repli sur le binaire Elementum embarque dans le paquet.
    """
    bundled = _bundled_daemon()
    if bundled and getattr(sys, "frozen", False):
        # Build packagé : le binaire embarque est construit depuis master
        # (seule source avec l'API /api) ; on l'utilise directement, la mise a
        # jour distante (binaires v0.1.119 sans /api) ne s'appliquerait pas.
        settings.daemon_path = bundled
        return
    if not settings.auto_update_daemon:
        if bundled and settings.daemon_path == "elementum":
            settings.daemon_path = bundled
        return
    try:
        from .updater import ensure_elementum

        install_dir = Path(settings.daemon_install_dir or default_config_dir() / "bin")
        settings.daemon_path = ensure_elementum(install_dir)
    except Exception as exc:
        log.warning("mise a jour auto du daemon echouee, repli sur %r: %s", settings.daemon_path, exc)
        if bundled:
            settings.daemon_path = bundled


def build_app(settings: Settings, splash=None) -> tuple[QApplication, MainWindow, DaemonManager]:
    qt_app = QApplication.instance() or QApplication(sys.argv)
    qt_app.setStyle("Fusion")
    from .ui.theme import stylesheet

    qt_app.setStyleSheet(stylesheet(settings.theme, settings.accent_color, settings.density, settings.tv_mode))

    from .i18n import tr

    if splash is not None:
        splash.show_message(tr("splash.daemon"))
    client = ElementumClient(
        host=settings.daemon_host,
        port=settings.daemon_port,
        api_prefix=settings.api_prefix,
    )
    manager = DaemonManager(
        client, settings.daemon_path, settings.autostart_daemon, work_dir=default_config_dir() / "daemon"
    )
    from .player import make_player

    player_path = settings.player_path
    bundled_mpv = bundled_resource("mpv.exe" if sys.platform.startswith("win") else "mpv")
    if bundled_mpv and player_path in ("", "mpv"):
        player_path = bundled_mpv
    elif not shutil.which(player_path or "mpv"):
        # Ni mpv embarque ni mpv dans le PATH : on installe mpv portable
        # dans %APPDATA%\pitare\bin\mpv (Windows uniquement).
        if splash is not None:
            splash.show_message(tr("splash.player.check"))
        from .player import ensure_portable_mpv

        if splash is not None:
            splash.show_message(tr("splash.player.download"))
        portable = ensure_portable_mpv(Path(default_config_dir()) / "bin")
        if portable:
            player_path = portable
            settings.player_path = portable
    player = make_player(settings.player_choice, player_path)
    if splash is not None:
        splash.show_message(tr("splash.ui"))
    window = MainWindow(settings, client, player)
    return qt_app, window, manager


def main() -> int:
    from .i18n import set_language, tr

    settings = load_settings()
    set_language(settings.language)
    qt_app = QApplication.instance() or QApplication(sys.argv)
    from .ui.splash import Splash

    splash = Splash(qt_app, settings.accent_color)
    splash.show_message(tr("splash.starting"))
    ensure_daemon_binary(settings)
    qt_app, window, manager = build_app(settings, splash=splash)

    splash.show_message(tr("splash.start"))
    daemon_ok = manager.ensure_running()
    if daemon_ok:
        # desactive les providers bloques par defaut (contenu libre de droits uniquement)
        from .providers.policy import apply_provider_policy

        apply_provider_policy(window.client)
    splash.show_message(tr("splash.ready"))
    splash.finish(window)

    if not daemon_ok:
        log_path = default_config_dir() / "daemon" / "elementum.log"
        QMessageBox.warning(
            window,
            "Daemon Elementum absent",
            "Le daemon Elementum n'est pas joignable sur "
            f"{settings.daemon_host}:{settings.daemon_port} et n'a pas pu etre lance. "
            "Pitare reessaie en arriere-plan.\n"
            f"Journal du daemon : {log_path}",
        )

    window.show()
    try:
        return qt_app.exec()
    finally:
        save_settings(settings)
        manager.stop()
