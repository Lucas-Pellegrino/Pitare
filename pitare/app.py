"""Point d'entree de l'application Qt."""

from __future__ import annotations

import logging
import shutil
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from .config import Settings, default_config_dir, load_settings, save_settings
from .daemon.client import ElementumClient
from .daemon.manager import DaemonManager
from .player import Player
from .resources import bundled_resource
from .ui.main_window import MainWindow

log = logging.getLogger(__name__)


def _bundled_daemon() -> str | None:
    return bundled_resource("elementum.exe" if sys.platform.startswith("win") else "elementum")


def extract_bundled_daemon(bundled: str, install_dir: Path) -> str:
    """Copie le daemon embarqué vers un chemin STABLE (hors _MEIPASS).

    PyInstaller onefile extrait dans Temp/_MEIxxxxx (unique par lancement) :
    le pare-feu Windows cree une règle par chemin de binaire et redemande
    l'autorisation à chaque démarrage. Depuis %APPDATA%/pitare/bin, une seule
    autorisation suffit. Recopie si le binaire embarqué a changé (hash).
    """
    import hashlib

    def _sha256(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as fh:  # hash par chunks : l'exe fait plusieurs dizaines de Mo
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    src = Path(bundled)
    dest_dir = Path(install_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    src_hash = _sha256(src)
    if dest.exists():
        try:
            if _sha256(dest) == src_hash:
                return str(dest)  # identique : on garde la copie (chemin stable)
        except OSError:
            pass
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    shutil.copyfile(src, tmp)
    tmp.replace(dest)  # remplacement atomique : pas de fenetre avec un exe tronqué
    return str(dest)


def purge_extracted_daemon(install_dir: Path) -> bool:
    """Supprime le daemon extrait du chemin stable (et son .tmp orphelin).

    Au prochain lancement, extract_bundled_daemon() le réinstalle depuis le
    paquet. Utile aussi pour nettoyer avant de désinstaller Pitare.
    Retourne True si un fichier a été supprimé. False si le daemon en cours
    d'exécution lock le binaire (Windows) : rien n'est supprimé.
    """
    dest_dir = Path(install_dir)
    removed = False
    for f in dest_dir.glob("elementum.exe*") if dest_dir.is_dir() else []:
        try:
            f.unlink()
            removed = True
        except OSError:
            pass  # exe locké (daemon en cours) ou droits insuffisants
    return removed


def ensure_daemon_binary(settings: Settings) -> None:
    """En build gelé, extrait le daemon embarqué vers un chemin stable.

    Pas de mise à jour distante : les binaires officiels d'Elementum n'ont
    pas l'API /api patchée de Pitare. En mode source, on laisse daemon_path
    tel quel (résolution via le PATH).
    """
    bundled = _bundled_daemon()
    if bundled and getattr(sys, "frozen", False):
        # Build packagé : le binaire embarque est construit depuis master
        # (seule source avec l'API /api). On l'extrait vers un chemin stable
        # (sinon le pare-feu Windows redemande une autorisation à chaque
        # lancement, le _MEIPASS de PyInstaller changeant à chaque fois).
        try:
            settings.daemon_path = extract_bundled_daemon(bundled, default_config_dir() / "bin")
        except OSError as exc:
            log.warning("extraction du daemon vers un chemin stable echouee, repli sur %r: %s", bundled, exc)
            settings.daemon_path = bundled


def _keep_all_qthreads_alive() -> None:
    """Filet de sécurité : garde une ref forte sur CHAQUE QThread créé.

    Un QThread détruit par le GC alors qu'il tourne encore dans un appel
    réseau provoque 'QThread: Destroyed while thread is still running' puis
    l'abort natif du process (crash au lancement, intermittent). En onefile
    avec des workers réseau longs, on préfère les garder vivants jusqu'à la
    fin du process plutôt que de risquer l'abort.
    """
    from PySide6.QtCore import QThread

    _orig_init = QThread.__init__
    _alive: list = []

    def _init(self, *a, **k):
        _orig_init(self, *a, **k)
        _alive.append(self)

    QThread.__init__ = _init
    globals()["_QT_ALIVE"] = _alive


def build_app(settings: Settings, splash=None) -> tuple[QApplication, MainWindow, DaemonManager]:
    qt_app = QApplication.instance() or QApplication(sys.argv)
    qt_app.setStyle("Fusion")
    _keep_all_qthreads_alive()
    from .ui.dwm import mica_enabled
    from .ui.theme import stylesheet

    qt_app.setStyleSheet(stylesheet(settings.theme, settings.accent_color, settings.density, settings.tv_mode,
                                    reduce_motion=settings.reduce_motion, mica=mica_enabled(settings),
                                    text_scale=settings.text_scale))
    from .ui.motion import set_reduce_motion

    set_reduce_motion(settings.reduce_motion)

    from .i18n import tr

    if splash is not None:
        splash.show_message(tr("splash.daemon"))
    client = ElementumClient(
        host=settings.daemon_host,
        port=settings.daemon_port,
        api_prefix=settings.api_prefix,
        lang=settings.language,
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
    window = MainWindow(settings, client, player, manager=manager)
    return qt_app, window, manager


def _setup_file_logging() -> None:
    """Journalise tout le logger 'pitare' (DEBUG) dans %APPDATA%/Pitare/pitare.log."""
    try:
        from .config import default_config_dir

        log_path = default_config_dir() / "pitare.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(log_path, encoding="utf-8")
        handler.setLevel(logging.DEBUG)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logger = logging.getLogger("pitare")
        logger.setLevel(logging.DEBUG)
        if not any(isinstance(h, logging.FileHandler) for h in logger.handlers):
            logger.addHandler(handler)
    except Exception:
        pass


def main() -> int:
    from .i18n import set_language, tr

    _setup_file_logging()
    log.info("pitare demarre, log fichier actif handlers=%s", logging.getLogger("pitare").handlers)
    settings = load_settings()
    set_language(settings.language)
    qt_app = QApplication.instance() or QApplication(sys.argv)
    from .ui.splash import Splash

    splash = Splash(qt_app, settings.accent_color)
    splash.show_message(tr("splash.starting"))
    ensure_daemon_binary(settings)
    qt_app, window, manager = build_app(settings, splash=splash)

    splash.show_message(tr("splash.start"))
    splash.show_message(tr("splash.ready"))
    splash.finish(window)
    window.show()

    # Démarrage du daemon en arrière-plan : ensure_running() peut bloquer 30 s,
    # la fenêtre doit rester réactive pendant ce temps.
    from .ui.workers import PollWorker

    def _start_daemon() -> bool:
        ok = manager.ensure_running()
        if ok:
            # désactive les providers bloqués par défaut (contenu libre de droits uniquement)
            from .providers.policy import apply_provider_policy

            apply_provider_policy(window.client)
        return ok

    def _on_daemon_started(ok: bool) -> None:
        if ok:
            window._on_daemon_ready()  # retente les genres (1er fetch fait daemon absent)
            window._refresh_daemon_label()
            return
        log_path = default_config_dir() / "daemon" / "elementum.log"
        from .ui.dialogs import warn

        warn(
            window,
            "Daemon Elementum absent",
            "Le daemon Elementum n'est pas joignable sur "
            f"{settings.daemon_host}:{settings.daemon_port} et n'a pas pu etre lance. "
            "Pitare reessaie en arriere-plan.\n"
            f"Journal du daemon : {log_path}",
        )

    start_worker = PollWorker(_start_daemon)
    window._daemon_start_worker = start_worker  # ref : jamais de QThread orphelin
    start_worker.done.connect(_on_daemon_started)
    start_worker.failed.connect(lambda _msg: None)
    start_worker.start()

    try:
        return qt_app.exec()
    finally:
        save_settings(settings)
        manager.stop()
