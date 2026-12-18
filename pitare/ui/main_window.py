"""Fenetre principale : sidebar, vues empilees, panneau details, mini-lecteur."""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from PySide6.QtCore import QByteArray, QPropertyAnimation, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QGraphicsOpacityEffect
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..config import Settings, default_config_dir, save_settings
from ..daemon.client import DaemonError, ElementumClient, TorrentResult
from ..i18n import set_language, tr
from ..library import Library, normalize_media_type, parse_work_key, work_key_of
from ..media import format_size, video_files
from ..player import Player, PlayerError
from ..subtitles import download_chosen, resolve_languages, search_subtitles, subtitle_search_name
from . import icons as ui_icons
from .anime_tab import AnimeTab
from .catalogue import CatalogueWidget
from .dialogs import warn
from .downloads_view import DownloadsView
from .library_view import LibraryView
from .media_detail_page import MediaDetailPage
from .mini_player import MiniPlayer
from .search_tab import SearchTab
from .sidebar import NavSidebar
from .theme import shadow
from .thumbnails import ThumbnailLoader
from .tokens import tokens


log = logging.getLogger("pitare")

RESUME_PREHEAT_CACHE_SECONDS = 30.0
RESUME_PREHEAT_TIMEOUT_SECONDS = 120.0


def resume_percent(library, uri: str) -> float | None:
    """Pourcentage de reprise d'une lecture, ou None. Uniquement une lecture en cours
    (0.02 <= p < 0.98) : à 100% (épisode vu), --start=100% lancerait le player sur la
    dernière frame -> fermeture immédiate."""
    p = library.get_progress(uri)
    return p * 100 if 0.02 <= p < 0.98 else None


class _PlayWorker(QThread):
    """Handshake /api/playback (+ sous-titres) dans un thread : le daemon met
    parfois ~30 s a bufferiser, l'UI affiche un loader pendant ce temps."""

    done = Signal(object, object)  # (session dict, ou TorrentResult pour l'auto-next), sub_path
    failed = Signal(str)
    progress = Signal(dict)  # etat intermediaire de la session (buffer_progress, download_rate...)

    def __init__(self, fn) -> None:
        super().__init__()
        self._fn = fn  # fn(progress_cb) -> (session, sub_path)
        self.cancelled = False

    def run(self) -> None:
        try:
            session, sub_path = self._fn(progress_cb=lambda s: self.progress.emit(s))
            if not self.cancelled:
                self.done.emit(session, sub_path)
        except DaemonError as exc:
            if not self.cancelled:
                self.failed.emit(str(exc))
        except Exception as exc:  # sous-titres : jamais bloquant
            if not self.cancelled:
                self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    _sub_candidates_ready = Signal(list)  # émis depuis le thread de recherche, slot dans le thread UI
    def __init__(self, settings: Settings, client: ElementumClient, player: Player, manager=None) -> None:
        super().__init__()
        self.settings = settings
        self.client = client
        self.player = player
        self.library = Library(default_config_dir() / "library.json")
        from ..daemon.library_cache import DaemonLibraryCache
        self.lib_cache = DaemonLibraryCache(default_config_dir() / "library_daemon_cache.json")
        self.queue: list[TorrentResult] = []
        self.current: TorrentResult | None = None
        self.session_id: str | None = None
        self._auto_next_fired = False  # une seule relance auto par lecture
        self._watched_marked = False  # épisode marqué vu une seule fois par lecture
        self._auto_next_worker: _PlayWorker | None = None  # reference pour eviter un thread orphelin
        self._poll_worker = None  # PollWorker en cours (playback)
        self._last_poll_error: str | None = None  # déduplique les erreurs transitoires
        self._last_playback_log = 0.0  # borne les traces live à une toutes les ~6 s
        self._preheat_sid: str | None = None
        self._preheat_deadline = 0.0
        self._health_worker = None  # PollWorker en cours (santé daemon)
        set_language(settings.language)

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(2000)
        self._status_timer.timeout.connect(self._poll_status)

        self._daemon_timer = QTimer(self)
        self._daemon_timer.setInterval(10000)
        self._daemon_timer.timeout.connect(self._refresh_daemon_label)
        self._daemon_timer.timeout.connect(self._refresh_badges)
        self._daemon_timer.start()

        self.setWindowTitle(tr("app.title"))

        # Fenêtre frameless + titlebar custom sur Windows (setting win11_frameless, kill-switch).
        # Hors win32 (macOS/Linux/offscreen CI) : barre de titre native, aucun changement.
        # IMPORTANT : setWindowFlags AVANT restoreGeometry — changer les flags reset la
        # géométrie (Qt recrée le handle natif) et la taille/position restaurée serait perdue.
        import sys as _sys

        self.titlebar = None
        self._frameless = bool(getattr(settings, "win11_frameless", True)) and _sys.platform.startswith("win")
        if self._frameless:
            self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)

        if settings.window_geometry and self.restoreGeometry(
            QByteArray.fromBase64(settings.window_geometry.encode("ascii"))
        ):
            pass  # géométrie restaurée (Qt valide l'écran ; sinon retourne False)
        else:
            # restoreGeometry échoue si la géométrie sauvée est hors écran / l'écran a
            # changé depuis : retombe sur la taille par défaut clampée à l'écran dispo
            screen = self.screen()
            avail = screen.availableGeometry() if screen is not None else None
            w, h = 1280, 720
            if avail is not None and not avail.isEmpty():
                w, h = min(w, avail.width()), min(h, avail.height())
                if not avail.contains(self.geometry()):
                    self.move(avail.topLeft())
            self.resize(w, h)

        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        if self._frameless:
            from .titlebar import TitleBar

            self.titlebar = TitleBar(self, tr)
            root.addWidget(self.titlebar)
        self.setMinimumSize(960, 600)
        # Mica (Win11 réel uniquement) : fond de fenêtre translucide, le matériau DWM transparaît
        from .dwm import mica_enabled

        self._mica = mica_enabled(settings)
        if self._mica:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        # Recherche (champ inline dans la sidebar ; Entrée lance la recherche dans
        # l'onglet, Ctrl+K ou l'icône loupe en mode rail ouvrent la command palette)
        # + pastille daemon : ils vivent dans la SIDEBAR (haut / pied de page) —
        # plus de topbar, le contenu principal gagne toute la hauteur (~60 px).
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("sideSearch")
        self.search_edit.setPlaceholderText(tr("search.placeholder"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setToolTip(tr("topbar.search.hint"))
        self.search_edit.returnPressed.connect(self._on_search_edit_return)
        self.search_btn = self.search_edit  # compat : la sidebar héberge ce widget
        self.daemon_label = QPushButton("")
        self.daemon_label.setObjectName("daemonPill")
        self.daemon_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.daemon_label.clicked.connect(self._show_daemon_health)

        body = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(body, 1)

        self.sidebar = NavSidebar(
            tr, settings.theme,
            collapsed=settings.sidebar_collapsed,
            on_toggle=self._on_sidebar_toggled,
            search_btn=self.search_btn,
            daemon_btn=self.daemon_label,
        )
        self.sidebar.search_icon_clicked.connect(self._open_palette)  # rail : loupe -> palette
        body.addWidget(self.sidebar)

        # cote contenu : les vues empilees directement, sans header de page
        # (supprimé 2026-12-13 : la sidebar suffit, ~32 px de hauteur gagnés)
        self.content_side = QWidget()
        self.content_side.setObjectName("contentSide")
        self.content_layout = QVBoxLayout(self.content_side)
        self.content_layout.setContentsMargins(16, 12, 16, 0)
        self.content_layout.setSpacing(0)
        self.stack = QStackedWidget()
        self._stack_anims: list = []  # refs vivantes des animations de fondu
        self.content_layout.addWidget(self.stack, 1)
        body.addWidget(self.content_side)

        self.search_tab = SearchTab(client, self.library, settings=settings)
        self.search_tab.play_requested.connect(self._play)
        self.search_tab.enqueue_requested.connect(self._enqueue)
        self.stack.addWidget(self.search_tab)

        self.films = CatalogueWidget(client, "movies")
        self.films.play_requested.connect(self._play)
        self.stack.addWidget(self.films)  # index 1

        self.series = CatalogueWidget(client, "shows")
        self.series.play_requested.connect(self._play)
        self.stack.addWidget(self.series)  # index 2

        self.anime_tab = AnimeTab(client)
        self.anime_tab.set_origins(list(getattr(settings, "anime_tmdb_origins", ["FR"])))
        self.stack.addWidget(self.anime_tab)

        self.downloads = DownloadsView(client)
        self.downloads.queue_play_at.connect(self._play_queued)
        self.downloads.queue_removed.connect(self._remove_queued)
        self.downloads.queue_cleared.connect(self._clear_queue)
        self.downloads.reopen_playback.connect(self._reopen_player)
        self.downloads.kill_player.connect(self._kill_player)
        self.downloads.stop_playback.connect(self._stop_session)
        self.downloads.pick_subtitles.connect(self._pick_subtitles_for_current)
        self._sub_candidates_ready.connect(self._on_sub_candidates)
        self.stack.addWidget(self.downloads)

        self.library_view = LibraryView(self.library, client, lib_cache=self.lib_cache)
        self.library_view.play_requested.connect(self._play)  # _play reprend via get_progress(uri)
        self.library_view.open_media.connect(self._open_work_detail)
        self.library_view.next_episode_requested.connect(self._play_next_episode)
        self.stack.addWidget(self.library_view)  # index 5

        # page detail plein ecran unique, partagee par Recherche et Catalogue
        self.detail_page = MediaDetailPage(client)
        self.detail_page.library = self.library
        self.detail_page.lib_cache = self.lib_cache
        self.detail_page.back_requested.connect(self._on_detail_back)
        self.detail_page.person_requested.connect(self.detail_page.show_person)  # cast cliquable -> page acteur
        self.detail_page.play_requested.connect(lambda s: self._play(s))
        self.detail_page.enqueue_requested.connect(self._enqueue)
        self.stack.addWidget(self.detail_page)  # index 6
        self._detail_return_row = 0

        from .settings_view import SettingsView

        self.settings_view = SettingsView(settings, client, manager=manager)
        self.settings_view.settings_applied.connect(self._apply_settings)
        self.settings_view.daemon_restarted.connect(lambda _ok: (self._on_daemon_ready(), self._refresh_daemon_label()))
        self.stack.addWidget(self.settings_view)  # index 7

        self.search_tab.open_media.connect(self._show_detail)
        self.films.open_media.connect(self._show_detail)
        self.series.open_media.connect(self._show_detail)
        self.anime_tab.open_media.connect(self._show_detail)

        self.sidebar.section_changed.connect(self._on_section)

        body.setStretchFactor(1, 1)

        self.mini = MiniPlayer(settings.theme)
        self.mini.reopen_clicked.connect(self._reopen_player)
        self.mini.kill_clicked.connect(self._kill_player)
        self.mini.info_clicked.connect(self._show_playback_in_downloads)
        self.mini.sub_clicked.connect(self._pick_subtitles_for_current)
        root.addWidget(self.mini)

        # vignette du mini-lecteur : loader dedie (cache disque partage "thumbs")
        self._mini_thumbs = ThumbnailLoader(default_config_dir() / "thumbs")
        self._mini_thumb_key = ""
        self._mini_thumbs.loaded.connect(self._on_mini_thumb)

        # la file d'attente vit dans la vue téléchargements (self.downloads.queue_panel)

        self.setCentralWidget(central)
        self.statusBar().showMessage("")
        self._refresh_daemon_label()

        # overlay loader affiche pendant le handshake de lecture (daemon lent a bufferiser) :
        # voile sombre plein écran + carte centrée (spinner + titre + stats live)
        self._play_worker: _PlayWorker | None = None
        self._play_generation = 0  # bump à chaque lancement/annulation : ignore les callbacks tardifs
        self._graveyard: list = []  # workers annulés : ref gardée jusqu'à leur fin réelle
        self._sub_thread: threading.Thread | None = None  # téléchargement .srt en parallèle du play
        self._sub_path = None
        self._sub_candidates: list = []
        self._sub_cancel = threading.Event()
        self._sub_timer: QTimer | None = None
        self.destroyed.connect(self._stop_play_workers)  # jamais de QThread detruit en vol
        self.busy_overlay = QWidget(central)
        self.busy_overlay.setObjectName("busyOverlay")
        busy_layout = QVBoxLayout(self.busy_overlay)
        busy_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.busy_card = QWidget()
        self.busy_card.setObjectName("busyCard")
        shadow(self.busy_card, level=4)
        card_layout = QVBoxLayout(self.busy_card)
        card_layout.setContentsMargins(32, 24, 32, 24)
        card_layout.setSpacing(16)
        card_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        from .logo import Loader

        self.busy_spinner = Loader(36, tokens(settings.theme, settings.accent_color)["accent_text"], self.busy_card)
        card_layout.addWidget(self.busy_spinner, 0, Qt.AlignmentFlag.AlignCenter)
        self.busy_label = QLabel("")
        self.busy_label.setObjectName("busyText")
        self.busy_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.busy_label.setWordWrap(True)
        self.busy_label.setMaximumWidth(420)
        card_layout.addWidget(self.busy_label)
        busy_layout.addWidget(self.busy_card)
        self.busy_overlay.setVisible(False)
        self._layout_busy()

        # pile de toasts (notifications non modales) en haut a droite
        from .toasts import ToastStack

        self.toasts = ToastStack(central, theme=settings.theme)

        QShortcut(QKeySequence("Ctrl+K"), self, activated=self._open_palette)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._open_palette)  # Ctrl+F ouvre aussi la palette
        QShortcut(QKeySequence("Ctrl+L"), self, activated=lambda: self.sidebar.set_current(0))
        QShortcut(QKeySequence("Ctrl+D"), self, activated=lambda: self.sidebar.set_current(3))  # anime
        QShortcut(QKeySequence("Ctrl+H"), self, activated=lambda: self.sidebar.set_current(4))  # téléchargements
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self._on_escape)
        QShortcut(QKeySequence("Alt+Left"), self, activated=self._on_alt_left)

        # pas de toast « reprendre » au lancement : la section Reprendre de l'accueil suffit

        # chrome Windows 11 natif : coins arrondis (+ Mica si activé) — R11 lot 3
        QTimer.singleShot(0, self._apply_win11_chrome)

        # initial theme for pixmap-painting widgets (cards/placeholders, F12)
        self._propagate_theme(settings.theme, settings.accent_color)

    def _apply_win11_chrome(self) -> None:
        """Coins arrondis natifs Win11 via DWM (no-op hors Win11). Mica si setting activé."""
        try:
            from .dwm import apply_win11_chrome

            apply_win11_chrome(int(self.winId()), mica=self._mica, dark=(self.settings.theme == "dark"))
        except Exception:
            pass  # jamais de crash pour du chrome

    def nativeEvent(self, eventType, message):  # noqa: N802 (override Qt)
        """WM_NCHITTEST : rend la fenêtre frameless déplaçable/resizable comme une native
        (drag via HTCAPTION sur la titlebar, resize par les 6 px de bord, snap layouts)."""
        if self._frameless and eventType == b"windows_generic_MSG":
            try:
                import ctypes
                from ctypes import wintypes

                from PySide6.QtCore import QPoint

                from .titlebar import HTCLIENT, WM_NCHITTEST, hit_test, physical_to_logical

                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_NCHITTEST:
                    x = wintypes.SHORT(msg.lParam & 0xFFFF).value
                    y = wintypes.SHORT((msg.lParam >> 16) & 0xFFFF).value
                    # lParam = pixels PHYSIQUES ecran ; Qt6 mapFromGlobal attend du
                    # LOGIQUE (device-independent) -> diviser par le DPR de la fenetre,
                    # sinon tout le hit-test est decale (boutons incliquables a != 100%)
                    gx, gy = physical_to_logical(x, y, self.devicePixelRatioF())
                    pt = self.mapFromGlobal(QPoint(gx, gy))
                    ht = self._nchit_test(pt.x(), pt.y())
                    # TOUJOURS repondre nous-memes, y compris HTCLIENT : sinon on retombe
                    # dans DefWindowProc, qui sur une fenetre WS_EX_LAYERED (Mica, fond
                    # alpha=0) fait un hit-test par alpha -> les pixels transparents
                    # laissent passer la souris jusqu'au bureau (clics "en dessous").
                    return True, ht
            except Exception:
                pass  # jamais de crash pour du hit-test
        return super().nativeEvent(eventType, message)

    def _nchit_test(self, x: int, y: int) -> int:
        """Hit-test testable sans événement natif (win32 frameless uniquement)."""
        from PySide6.QtCore import QPoint

        from .titlebar import HTCLIENT, hit_test

        if self.titlebar is None:
            return HTCLIENT
        tr_rect = self.titlebar.geometry()
        tr_rect.moveTopLeft(self.titlebar.mapTo(self, QPoint(0, 0)))
        btn_rects = []
        for b in (self.titlebar.min_btn, self.titlebar.max_btn, self.titlebar.close_btn):
            r = b.geometry()
            r.moveTopLeft(b.mapTo(self, QPoint(0, 0)))
            btn_rects.append(r)
        return hit_test(x, y, self.width(), self.height(), tr_rect, btn_rects)

    def _on_alt_left(self) -> None:
        """Alt+Left : même sémantique que Echap — back interne de la fiche détail."""
        if QApplication.activeModalWidget() is not None:
            return
        if self.stack.currentIndex() == 6:
            self.detail_page.back()

    def _on_escape(self) -> None:
        """Echap : annule le chargement en cours, ou revient en arriere depuis la
        fiche detail. N'arrete JAMAIS la lecture (trop dangereux) : le bouton
        Stop du mini-lecteur est prevu pour ca.

        Les dialogues modaux gerent Echap nativement (reject) : on ne s'en mele pas.
        """
        if QApplication.activeModalWidget() is not None:
            return
        if self.busy_overlay.isVisible() and self._play_worker is not None:
            # Annulation réelle : flag + déconnexion + graveyard + génération bump,
            # sinon le worker en vol pouvait démarrer la lecture APRÈS Échap
            # (revue globale 2026-12-15, constat #3).
            from .workers import cancel_worker

            self._play_generation += 1
            cancel_worker(self._play_worker, self._graveyard)
            self._play_worker = None
            self._hide_busy()
            return
        if self.stack.currentIndex() == 6:
            self._on_detail_back()

    def paintEvent(self, event) -> None:  # noqa: N802 (override Qt)
        """Peint explicitement le fond fenetre en DÉGRADÉ linéaire vertical
        (win_grad_top -> win_grad_bottom) sur TOUTE la rect, alpha > 0 garanti.

        En Mica la fenetre est WS_EX_LAYERED et le DWM la hit-teste pixel par pixel :
        alpha 0 = click-through vers les fenetres du dessous (clics "sous" la fenetre).
        Le QSS ne garantit pas que le fond de la fenetre top-level translucide soit
        peint dans le bitmap, donc on peint nous-memes le dégradé (alpha 0.92 en Mica,
        jamais 0). Hors Mica le QSS peint le même dégradé en opaque.
        """
        from PySide6.QtGui import QColor, QLinearGradient, QPainter

        from .tokens import parse_rgba, tokens

        t = tokens(self.settings.theme, self.settings.accent_color, mica=self._mica)
        grad = QLinearGradient(0, 0, 0, self.height())
        for pos, key in ((0.0, "win_grad_top"), (1.0, "win_grad_bottom")):
            r, g, b, a = parse_rgba(t[key])
            # jamais 0 : anti click-through (hit-test DWM des fenetres WS_EX_LAYERED)
            grad.setColorAt(pos, QColor(r, g, b, max(1, int(round(a * 255)))))
        p = QPainter(self)
        p.fillRect(self.rect(), grad)
        p.end()
        super().paintEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout_busy()
        self.toasts.resize_to_parent()

    def notify(self, message: str, kind: str = "info", **kw) -> None:
        self.toasts.push(message, kind, **kw)

    def _layout_busy(self) -> None:
        central = self.centralWidget()
        if central is not None:
            self.busy_overlay.setGeometry(central.rect())

    def _show_busy(self, text: str) -> None:
        self._layout_busy()
        self.busy_label.setText(text)
        self.busy_overlay.setVisible(True)
        self.busy_overlay.raise_()

    def _hide_busy(self) -> None:
        self.busy_overlay.setVisible(False)

    def _show_detail(self, result) -> None:
        # Ne pas écraser la vue d'origine si on ouvre une fiche depuis une fiche
        # (Ctrl+K, filmographie d'un acteur) : "Précédent" doit toujours fonctionner.
        if self.stack.currentIndex() != 6:
            self._detail_return_row = self.stack.currentIndex()
        self.detail_page.show_media(result)
        self._switch_stack(6)

    def _open_work_detail(self, work: dict) -> None:
        """Ouvre la fiche média d'une œuvre de la bibliothèque.

        Une œuvre peut être incomplète (work_key + last_title seuls, ex. entrée
        ancienne enregistrée sans métadonnées) : l'identité est alors parsée
        depuis work_key, et le titre lisible vient de last_title (jamais la clé
        technique 'tmdb:tv:42')."""
        # parse tolérant : une vieille work_key "anilist:<id>" (legacy, migration hors code)
        # est encore reconnue -> kind "tv" via l'alias anime->tv, sans plantage
        key_kind, key_tmdb, _key_anilist = parse_work_key(str(work.get("work_key") or ""))
        try:
            tmdb_id = int(work.get("tmdb_id") or 0)
        except (TypeError, ValueError):
            tmdb_id = 0
        tmdb_id = tmdb_id or key_tmdb
        kind = normalize_media_type(work.get("kind") or key_kind or ("tv" if tmdb_id else "movie"))
        result = TorrentResult(
            title=work.get("title") or work.get("last_title") or work.get("work_key") or "",
            uri=work.get("last_uri") or "",
            media_type=kind,
            extra={"tmdb_id": tmdb_id,
                   "poster": work.get("poster") or "",
                   "overview": work.get("overview") or "",
                   "local": True},
        )
        self._show_detail(result)

    def _on_detail_back(self) -> None:
        self._switch_stack(self._detail_return_row)

    def _local_results_for(self, query: str) -> list:
        """Entrées de la bibliothèque (works + history) qui matchent la requête (dédup par titre)."""
        q = query.lower()
        local: list[TorrentResult] = []
        seen: set[str] = set()
        titles_seen: set[str] = set()  # dédup par titre : 2 torrents du même film = 1 carte
        for work in self.library.works():
            title = work.get("last_title") or work.get("title") or ""
            key = work.get("work_key") or ""
            tkey = title.lower()
            if not title or key in seen or tkey in titles_seen or q not in tkey:
                continue
            seen.add(key)
            titles_seen.add(tkey)
            local.append(TorrentResult(
                title=title, uri=work.get("last_uri") or "",
                media_type=work.get("kind") or "movie",
                extra={**work, "local": True},
            ))
        for entry in self.library.history():
            uri = entry.get("uri", "")
            wk = entry.get("work_key") or ""
            tkey = (entry.get("title") or "").lower()
            if not uri or wk in seen or uri in seen or tkey in titles_seen or q not in tkey:
                continue
            seen.add(uri)
            titles_seen.add(tkey)
            local.append(TorrentResult(title=entry.get("title", ""), uri=uri, media_type="torrent",
                                       extra={**entry, "local": True}))
        return local

    def _on_search_edit_return(self) -> None:
        """Entrée dans le champ de la sidebar : lance la recherche et vide le champ."""
        query = self.search_edit.text()
        self.search_edit.clear()
        self._on_global_search(query)

    def _on_global_search(self, query: str = "") -> None:
        query = query.strip()
        if not query:
            return
        local = self._local_results_for(query)
        self.sidebar.set_current(0)
        self.search_tab.run_search(query, local=local)

    def _open_palette(self) -> None:
        """Ouvre la command palette (Ctrl+K / clic top bar)."""
        from .command_palette import CommandPalette

        dlg = CommandPalette(self)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)  # pas d'accumulation de dialogues (constat #18)
        dlg.exec()

    def _switch_stack(self, index: int, duration: int = 180) -> None:
        """Change de vue avec un fondu de 180 ms (le nouveau widget fade in par-dessus).

        En offscreen (tests/captures) : switch immédiat, rendus nets.
        """
        import os

        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            duration = 0
        if index == self.stack.currentIndex():
            self._sync_content_margins(index)
            return
        w = self.stack.widget(index)
        if w is None or duration <= 0:
            self.stack.setCurrentIndex(index)
            self._sync_content_margins(index)
            return
        eff = QGraphicsOpacityEffect(w)
        w.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", self)
        anim.setDuration(duration)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        self.stack.setCurrentIndex(index)
        anim.start()
        self._stack_anims.append(anim)  # refs vivantes jusqu'à la fin
        self._sync_content_margins(index)

    def _stop_play_workers(self) -> None:
        """Annule coopérativement les workers de lecture en vol (jamais terminate())."""
        from .workers import cancel_worker

        for attr in ("_play_worker", "_auto_next_worker"):
            worker = getattr(self, attr, None)
            setattr(self, attr, None)
            cancel_worker(worker, self._graveyard)

    def _on_mini_thumb(self, key: str, pix) -> None:
        """Reçoit la vignette du média en cours (thread GUI) et l'affiche."""
        if key == self._mini_thumb_key and pix is not None:
            self.mini.set_thumb(pix)

    def closeEvent(self, event) -> None:
        """Arrete les workers en vol avant teardown (un QThread detruit en cours
        d'execution fait avorter le process avec 'QThread: Destroyed while...')."""
        self._mini_thumbs.stop()
        self.anime_tab.stop()
        self.films.stop()
        self.series.stop()
        self.detail_page._stop_worker()
        self._stop_play_workers()
        from .workers import drain_graveyards

        drain_graveyards(
            (self, self.detail_page, self.search_tab, self.anime_tab,
             self.films, self.series, self.library_view, self.downloads),
            timeout_ms=2000,
        )
        try:
            self._on_stop()  # arrête le lecteur mpv/VLC + stop_playback côté daemon
        except Exception:
            pass
        self.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
        try:
            save_settings(self.settings, default_config_dir() / "settings.json")
        except OSError:
            pass
        super().closeEvent(event)

    def _sync_content_margins(self, stack_index: int) -> None:
        """Marges du panneau de contenu : page détail plein écran (index 6) en (0,0,0,0),
        pages normales en (16,12,16,0). (Header de page #pageTitle supprimé 2026-12-13.)"""
        if stack_index == 6:
            self.content_layout.setContentsMargins(0, 0, 0, 0)  # détail vraiment plein écran
        else:
            self.content_layout.setContentsMargins(16, 12, 16, 0)

    def _on_section(self, row: int) -> None:
        # row 6 de la sidebar = onglet Paramètres, stocké à l'index 7 du stack
        # (l'index 6 reste la page détail plein écran, hors navigation)
        self._switch_stack(7 if row == 6 else row)  # met aussi à jour le header de contenu
        if row == 1:
            self.films.ensure_loaded()  # chargement lazy à l'ouverture de l'onglet
        elif row == 2:
            self.series.ensure_loaded()
        if row == 3:
            self.anime_tab.ensure_discover_caps()  # retente les caps si le 1er fetch a échoué (daemon absent)
        if row == 4:
            self.downloads.start()
        else:
            self.downloads.stop()
        if row == 5:
            self.library_view.refresh()

    def _on_sidebar_toggled(self, collapsed: bool) -> None:
        """Persiste le choix rail/étendu de la sidebar."""
        self.settings.sidebar_collapsed = collapsed
        from ..config import save_settings
        try:
            save_settings(self.settings)
        except OSError:
            pass

    def _refresh_badges(self) -> None:
        """Badges sidebar : téléchargements actifs (dernier health en cache) + lectures en cours."""
        h = getattr(self, "_health", None) or {}
        n_dl = int(h.get("torrents_active") or 0) if isinstance(h, dict) else 0
        self.sidebar.set_badge(4, str(n_dl) if n_dl else None)  # Téléchargements
        n_ongoing = len(self.library.resumable_entries())
        self.sidebar.set_badge(5, str(n_ongoing) if n_ongoing else None)  # Bibliothèque

    def _on_daemon_ready(self) -> None:
        """Le daemon vient de devenir joignable : retente le chargement des genres
        et des caps discover (le 1er fetch des onglets, au __init__, a pu échouer
        daemon absent)."""
        for tab in (self.films, self.series):
            tab.ensure_genres()
        self.anime_tab.ensure_genres()
        self.anime_tab.ensure_discover_caps()
        self.search_tab._load_media_genres()

    def _refresh_daemon_label(self) -> None:
        """Santé du daemon en arrière-plan (health() = 3 requêtes : ne bloque pas l'UI)."""
        if self._health_worker is not None and self._health_worker.isRunning():
            return
        from .workers import PollWorker, bind_worker

        w = PollWorker(self.client.health)
        bind_worker(self, '_health_worker', w)  # ref libérée au 'finished' réel
        w.done.connect(self._on_health_done)
        w.failed.connect(lambda _msg: None)
        w.start()

    def _on_health_done(self, h: dict) -> None:
        self._health = h  # la ref du worker est libérée au 'finished' (bind_worker)
        if h.get("online"):
            self.sidebar.set_daemon_text(
                tr("daemon.health.online").format(
                    version=h.get("version") or "?",
                    providers=f'{h["providers_enabled"]}/{h["providers_total"]}',
                )
            )
            t = tokens(self.settings.theme)
            # texte sombre sur fond ok clair : ~10:1 (blanc n'était que 1.92:1)
            self.daemon_label.setStyleSheet(
                f"QPushButton#daemonPill {{ background: {t['ok']}; color: #0A0C10; }}"
            )
        else:
            self.sidebar.set_daemon_text(tr("daemon.offline"))
            t = tokens(self.settings.theme)
            self.daemon_label.setStyleSheet(f"QPushButton#daemonPill {{ background: {t['danger']}; color: #ffffff; }}")
        self.daemon_label.setToolTip(self.client.base_url)

    def _daemon_health_menu_texts(self) -> list[str]:
        """Lignes du menu de sante — testable sans ouvrir le menu modal."""
        h = getattr(self, "_health", {}) or {}
        if not h.get("online"):
            return [tr("daemon.offline")]
        return [
            tr("daemon.health.version").format(version=h.get("version") or "?"),
            tr("daemon.health.providers").format(enabled=h["providers_enabled"], total=h["providers_total"]),
            tr("daemon.health.torrents").format(n=h["torrents_active"]),
            self.client.base_url,
        ]

    def _daemon_menu_items(self) -> list[tuple[str, bool, object]]:
        """(texte, enabled, callback) du menu du badge daemon — testable sans QMenu.exec."""
        items = [(t, False, None) for t in self._daemon_health_menu_texts()]
        items.append((tr("daemon.health.refresh"), True, self._refresh_daemon_label))
        items.append((tr("daemon.health.check_providers"), True, self._check_providers))
        return items

    def _show_daemon_health(self) -> None:
        menu = QMenu(self)
        for text, enabled, _cb in self._daemon_menu_items()[:len(self._daemon_health_menu_texts())]:
            menu.addAction(text).setEnabled(enabled)
        menu.addSeparator()
        for text, enabled, cb in self._daemon_menu_items()[len(self._daemon_health_menu_texts()):]:
            act = menu.addAction(text)
            act.setEnabled(enabled)
            if cb is not None:
                act.triggered.connect(cb)
        menu.exec(self.daemon_label.mapToGlobal(self.daemon_label.rect().bottomLeft()))

    def _check_providers(self) -> None:
        """Vérifie tous les providers en arrière-plan (menu du badge daemon)."""
        if getattr(self, "_check_worker", None) is not None and self._check_worker.isRunning():
            return
        from .workers import PollWorker, bind_worker
        from ..providers.policy import check_all_providers
        self.notify(tr("daemon.check.running"), "info")
        w = PollWorker(lambda: check_all_providers(self.client))
        bind_worker(self, '_check_worker', w)
        w.done.connect(self._on_check_done)
        w.failed.connect(lambda _m: self.notify(tr("daemon.check.fail"), "error"))
        w.start()

    def _on_check_done(self, recap: dict) -> None:
        if not recap or not recap.get("checked"):
            self.notify(tr("daemon.check.fail"), "error")
        else:
            self.notify(
                tr("daemon.check.done").format(
                    checked=recap["checked"],
                    ok=recap["ok"] + recap["empty"],
                    failed=recap["failed"],
                ),
                "success" if not recap["failed"] else "warning",
            )
        self._refresh_daemon_label()

    def _play_entry(self, entry: dict) -> None:
        """Reprise depuis l'historique/la palette : reconstruit un TorrentResult
        AVEC les métadonnées de l'entrée (sinon la reprise repartait sur
        local:<uri> sans type/ids, et record_play perdait poster/kind —
        constat #4)."""
        extra = {k: entry[k] for k in ("work_key", "kind", "tmdb_id",
                                       "poster", "season", "episode")
                 if entry.get(k) not in (None, "", 0)}
        self._play(TorrentResult(title=entry.get("title", ""), uri=entry.get("uri", ""),
                                 media_type=entry.get("kind") or "movie", extra=extra),
                   start_percent=entry.get("progress", 0) * 100)

    def _on_play_failed(self, gen: int, message: str) -> None:
        if gen != self._play_generation:
            log.info("play: echec tardif ignore (gen %s != %s) : %s", gen, self._play_generation, message)
            return  # worker annulé/remplacé entre-temps : événement tardif ignoré
        log.warning("play: echec (gen %s) : %s", gen, message)
        self._clear_resume_preheat()
        if self._play_worker is not None:
            self._play_worker = None
        self._hide_busy()
        self.notify(tr("toast.play_failed").format(message=message), "error")
        warn(self, tr("play.no_stream_title"), message)

    def _sync_queue(self) -> None:
        """Pousse l'état de self.queue vers le panneau file de la vue téléchargements."""
        self.downloads.set_queue_titles([r.title for r in self.queue])

    def _enqueue(self, result: TorrentResult) -> None:
        self.queue.append(result)
        self._sync_queue()
        self.statusBar().showMessage(f"+ file d'attente ({len(self.queue)}) : {result.title}")
        self.notify(tr("toast.queued").format(title=result.title), "info")

    def _play_queued(self, i: int) -> None:
        if 0 <= i < len(self.queue):
            self._play(self.queue.pop(i))
        self._sync_queue()

    def _remove_queued(self, i: int) -> None:
        """Retrait depuis le panneau file d'attente."""
        if 0 <= i < len(self.queue):
            self.queue.pop(i)
        self._sync_queue()

    def _clear_queue(self) -> None:
        self.queue.clear()
        self._sync_queue()

    def _media_key_of(self, result: TorrentResult) -> str:
        """Clé d'œuvre d'un résultat de lecture : media_key TMDB, sinon local:<uri>."""
        return work_key_of(result)

    def _play(self, result: TorrentResult, start_percent: float | None = None, ask_sub: bool = True) -> None:
        if not result.uri:
            return
        if self._play_worker is not None and self._play_worker.isRunning():
            return  # un lancement est déjà en cours (double-clic = double signal) : on ignore
        self._show_busy(tr("play.loading").format(title=result.title))
        # plus de dialogue de langue : la recherche de sous-titres démarre en
        # parallèle et le picker (si 2+ résultats) s'affiche ensuite.
        self._start_play_worker(result, start_percent, ask_sub=ask_sub and self.settings.ask_subtitle_language)

    def _start_play_worker(self, result: TorrentResult, start_percent: float | None, file_index: int | None = None, ask_sub: bool = True) -> None:
        self._clear_resume_preheat()
        if start_percent is None:
            start_percent = resume_percent(self.library, result.uri)
        tmdb_id = result.extra.get("tmdb_id") or 0
        mt = normalize_media_type(result.media_type)
        season = result.extra.get("season")
        episode = result.extra.get("episode")
        # une série reprise avec saison+épisode part en type "episode" (sinon le
        # daemon recevait type=movie et ignorait saison/épisode)
        if mt == "episode" or (mt == "tv" and season is not None and episode is not None):
            kind = "episode"
        else:
            kind = "movie"
        info_hash = str(result.extra.get("info_hash") or "")

        # Le sous-titre est telecharge EN PARALLELE du handshake play : le daemon met
        # parfois ~30 s (voire plus) a bufferiser, et attendre avant de lancer la recherche
        # .srt le ferait arriver trop tard (voire jamais si le play echoue).
        self._sub_cancel.set()
        self._sub_cancel = threading.Event()
        self._sub_path = None
        self._sub_candidates = []
        sub_cancel = self._sub_cancel
        _log = logging.getLogger("pitare")

        def _sub_job():
            try:
                if not ask_sub:
                    return  # « ne plus proposer au lancement » : aucun sous-titre auto
                langs = resolve_languages(None, self.settings.subtitle_language,
                                          self.settings.subtitle_fallback_language)
                if not langs:
                    return
                # search_name propre depuis la fiche (ex. "Serie S02E02") : le titre brut
                # du torrent peut être en numérotation absolue, lu S01E27 par guessit.
                extra = result.extra if isinstance(result.extra, dict) else {}
                search_name = subtitle_search_name(extra)
                _log.info("sub job: recherche pour %r (search_name=%r langs=%s)", result.title, search_name, langs)
                self.notify(tr("toast.subtitle_searching"), "info")
                candidates = search_subtitles(
                    result.title,
                    langs,
                    Path(default_config_dir() / "subtitles"),
                    self.settings.opensubtitles_username,
                    self.settings.opensubtitles_password,
                    search_name=search_name,
                )
                if sub_cancel.is_set():
                    return
                self._sub_candidates = candidates
                # remontée dans le thread UI : le picker est un QDialog
                self._sub_candidates_ready.emit(list(candidates))
                _log.info("sub job: %d candidat(s) pour %r", len(candidates), result.title)
            except Exception as exc:
                _log.warning("sub job echoue pour %r: %s", result.title, exc)

        self._sub_thread = threading.Thread(target=_sub_job, daemon=True)
        self._sub_thread.start()

        def fn(progress_cb=lambda s: None):
            _log.info("play worker: title=%r langs_settings=%s/%s ask_sub=%s",
                      result.title, self.settings.subtitle_language,
                      self.settings.subtitle_fallback_language, ask_sub)
            try:
                session = self.client.play(result.uri, tmdb_id, kind, season, episode,
                                           file_index=file_index, info_hash=info_hash,
                                           progress_cb=progress_cb, start_percent=start_percent)
            except Exception:
                _log.exception("play worker: exception pour %r (info_hash=%s file_index=%s)",
                               result.title, info_hash, file_index)
                raise
            return session, None  # le .srt (picker) arrive en parallèle, sub-add à chaud ensuite

        worker = _PlayWorker(fn)
        self._play_generation += 1
        gen = self._play_generation
        worker.done.connect(lambda s, sub, w=worker, g=gen: self._on_play_done(g, w, result, s, sub, start_percent, file_index))
        worker.failed.connect(lambda msg, g=gen: self._on_play_failed(g, msg))
        worker.progress.connect(lambda s, g=gen: self._on_play_progress(g, result, s))
        self._play_worker = worker
        worker.start()

    def _check_player_alive(self, title: str) -> None:
        """Alerte si le lecteur est mort juste apres le lancement."""
        if self.player.is_playing():
            return
        log.warning("play: lecteur mort juste apres lancement pour %r (exit=%s)",
                    title, getattr(self.player, "exit_code", lambda: None)())
        tail = self.player.log_tail()
        body = tr("player.crashed_body").format(title=title)
        if tail:
            body += f"\n\n{self.player.log_path}:\n{tail[-800:]}"
        warn(self, tr("player.error_title"), body)

    def _poll_subtitle(self) -> None:
        """Ajoute le .srt à chaud (sub-add) quand le thread de téléchargement termine."""
        if self._sub_path is not None:
            try:
                self.player.add_subtitle(str(self._sub_path))
                lang = Path(self._sub_path).stem.split(".")[-1].upper()
                self.notify(tr("toast.subtitle").format(lang=lang), "success")
            except Exception:
                pass
            if self._sub_timer is not None:
                self._sub_timer.stop()
        elif self._sub_thread is None or not self._sub_thread.is_alive():
            if self._sub_timer is not None:
                self._sub_timer.stop()

    def _on_play_progress(self, gen: int, result: TorrentResult, session: dict) -> None:
        """Met a jour l'overlay de chargement avec les stats live du buffering."""
        if gen != self._play_generation or self._play_worker is None:
            log.debug("play: progress ignore (gen %s != %s ou worker termine)", gen, self._play_generation)
            return  # handshake terminé ou annulé : on ignore les evenements tardifs
        percent = float(session.get("buffer_progress") or 0)
        rate = int(session.get("download_rate") or 0)
        peers = int(session.get("peers") or 0)
        seeds = int(session.get("seeds") or 0)
        rate_txt = f"{format_size(rate)}/s" if rate else "-"
        self._show_busy(tr("play.loading.stats").format(
            title=result.title, percent=percent, rate=rate_txt, peers=peers, seeds=seeds))

    def _on_play_done(self, gen: int, worker, result: TorrentResult, session: dict, sub_path, start_percent: float | None, file_index: int | None) -> None:
        if gen != self._play_generation:
            log.info("play: resultat tardif ignore (gen %s != %s) : lecture remplacee ou annulee",
                     gen, self._play_generation)
            return  # annulé (Échap) ou remplacé par un autre lancement : on n'ouvre pas le player
        if self._play_worker is worker:
            self._play_worker = None
        if session.get("state") == "choosing_file" and file_index is None:
            files = session.get("files") or []
            videos = video_files(
                [{"name": f.get("name", ""), "size": f.get("size_bytes", 0), "index": f.get("index")} for f in files]
            )
            log.info("play: choosing_file pour %r : %d fichier(s) dont %d video(s)",
                     result.title, len(files), len(videos))
            if len(videos) == 1:
                # une seule vidéo : auto-sélection au lieu d'un faux « no stream »
                log.info("play: auto-selection du fichier unique %r (index %s)",
                         videos[0].get("name"), videos[0].get("index"))
                self._show_busy(tr("play.loading").format(title=result.title))
                self._start_play_worker(result, start_percent, file_index=videos[0].get("index"))
                return
            if len(videos) > 1:
                from .episode_dialog import EpisodeDialog

                log.info("play: picker de fichiers affiche pour %r (%d videos)", result.title, len(videos))
                dialog = EpisodeDialog(result.title, videos, self)
                if not dialog.exec():
                    log.info("play: picker annule pour %r", result.title)
                    self._hide_busy()
                    return
                log.info("play: fichier choisi (index %s) pour %r", dialog.selected_index, result.title)
                self._show_busy(tr("play.loading").format(title=result.title))
                self._start_play_worker(result, start_percent, file_index=dialog.selected_index)
                return
            # 0 vidéo : message explicite au lieu du fall-through muet vers « no stream »
            log.warning("play: choosing_file sans video pour %r (%d fichier(s) non video)",
                        result.title, len(files))
            self._hide_busy()
            warn(self, tr("play.no_stream_title"), tr("play.no_video_body"))
            return
        stream_url = session.get("stream_url")
        if not stream_url:
            self._hide_busy()
            warn(self, tr("play.no_stream_title"), tr("play.no_stream_body"))
            return
        self.session_id = session.get("id")
        log.info("play: session daemon %s prete, lancement du lecteur pour %r", session.get("id"), result.title)
        preheat = self._resume_preheat_enabled(start_percent)
        play_kwargs = {"start_paused": True} if preheat else {}
        try:
            self.player.play(stream_url, sub_path, start_percent,
                             subtitle_lang=self.settings.subtitle_language, **play_kwargs)
            if sub_path is None and self._sub_thread is not None and self._sub_thread.is_alive():
                # le .srt est encore en telechargement : poll toutes les 500 ms et
                # on l'ajoute a chaud (sub-add) des qu'il est pret
                if self._sub_timer is None:
                    self._sub_timer = QTimer(self)
                    self._sub_timer.setInterval(500)
                    self._sub_timer.timeout.connect(self._poll_subtitle)
                self._sub_timer.start()
        except PlayerError as exc:
            self._hide_busy()
            warn(self, tr("player.error_title"), str(exc))
            return
        # mpv peut demarrer puis mourir aussitot (URL refusee, pas
        # d'affichage, hwdec casse...) : sans ce controle, aucun message.
        QTimer.singleShot(3000, lambda: self._check_player_alive(result.title))
        self.current = result
        self._auto_next_fired = False
        self._watched_marked = False
        if sub_path:
            self.notify(tr("toast.subtitle").format(lang=self.settings.subtitle_language), "success")
        self.mini.show_track(result.title)
        # vignette du mini-lecteur : poster de la fiche si dispo, placeholder sinon
        extra = result.extra if isinstance(getattr(result, "extra", None), dict) else {}
        poster_url = extra.get("poster") or extra.get("image") or extra.get("backdrop")
        tmdb_id = int(extra.get("tmdb_id") or 0)
        self._mini_thumb_key = f"poster:{tmdb_id}" if tmdb_id else f"mini:{result.title}"
        self._mini_thumbs.request(self._mini_thumb_key, poster_url, result.title)
        self.mini.set_reopen_enabled(False)  # lecteur vivant : bouton réouvrir inutile
        if preheat:
            self._begin_resume_preheat(self.session_id)
        else:
            self._hide_busy()
            self.statusBar().showMessage(f"Lecture : {result.title}")
            self.notify(tr("toast.play_started").format(title=result.title), "success")
        self._status_timer.start()

    def _clear_resume_preheat(self) -> None:
        self._preheat_sid = None
        self._preheat_deadline = 0.0

    def _resume_preheat_enabled(self, start_percent) -> bool:
        return bool(start_percent and start_percent > 0
                    and getattr(self.player, "supports_resume_preheat", False))

    def _begin_resume_preheat(self, sid: str) -> None:
        self._preheat_sid = sid
        self._preheat_deadline = time.monotonic() + RESUME_PREHEAT_TIMEOUT_SECONDS
        self._show_busy(tr("play.preheating").format(
            title=self.current.title if self.current else "", cache="?",
            remaining=int(RESUME_PREHEAT_TIMEOUT_SECONDS)))
        log.info("play: preheat debut sid=%s", sid)

    def _poll_resume_preheat(self, sid: str, diagnostics: dict) -> None:
        if sid != self._preheat_sid:
            return
        cache = diagnostics.get("cache_seconds")
        underrun = diagnostics.get("underrun")
        if (isinstance(cache, (int, float))
                and cache >= RESUME_PREHEAT_CACHE_SECONDS and underrun is False):
            self._finish_resume_preheat()
            return
        now = time.monotonic()
        if now >= self._preheat_deadline:
            self._fail_resume_preheat(tr("play.preheat_timeout"))
            return
        remaining = max(0, int(self._preheat_deadline - now))
        cache_txt = f"{cache:.1f}s" if isinstance(cache, (int, float)) else "?"
        self._show_busy(tr("play.preheating").format(
            title=self.current.title if self.current else "",
            cache=cache_txt, remaining=remaining))
        if now - self._last_playback_log >= 6.0:
            self._last_playback_log = now
            log.info("play: preheat sid=%s cache=%s underrun=%s remaining=%s",
                     sid, cache_txt, underrun, remaining)

    def _finish_resume_preheat(self) -> None:
        sid = self._preheat_sid
        try:
            self.player.pause(False)
        except PlayerError as exc:
            self._fail_resume_preheat(str(exc))
            return
        self._clear_resume_preheat()
        self._hide_busy()
        if self.current is not None:
            self.statusBar().showMessage(f"Lecture : {self.current.title}")
            self.notify(tr("toast.play_started").format(title=self.current.title), "success")
        log.info("play: preheat termine sid=%s", sid)

    def _fail_resume_preheat(self, message: str) -> None:
        sid = self._preheat_sid or self.session_id
        self._clear_resume_preheat()
        if sid:
            try:
                self.client.stop_playback(sid)
            except DaemonError:
                pass
        self.session_id = None
        self._status_timer.stop()
        self.player.stop()
        self.mini.set_reopen_enabled(False)
        self._hide_busy()
        warn(self, tr("player.error_title"), message)

    def _poll_status(self) -> None:
        """Poll playback en arrière-plan : jamais d'appel réseau/joueur bloquant dans le thread UI."""
        if not self.session_id:
            return
        if self._poll_worker is not None and self._poll_worker.isRunning():
            return  # un poll en cours suffit
        sid = self.session_id

        def fn():
            try:
                session = self.client.playback_status(sid, fast=True)
            except DaemonError as exc:
                # Retour typé + sid par done : failed() ne porte que str et perdrait
                # le status HTTP ; le sid évite de purger une session plus récente.
                return sid, exc, 0.0, 0.0
            try:
                pos = float(self.player.get_property("time-pos") or 0)
                dur = float(self.player.get_property("duration") or 0)
            except PlayerError:
                pos = dur = 0.0
            diagnostics = {"cache_seconds": None, "paused_for_cache": None, "underrun": None}
            for key, prop, converter in (
                ("cache_seconds", "demuxer-cache-duration", float),
                ("paused_for_cache", "paused-for-cache", bool),
            ):
                try:
                    value = self.player.get_property(prop)
                    if value is not None:
                        diagnostics[key] = converter(value)
                except (PlayerError, TypeError, ValueError):
                    pass  # propriété absente (VLC) ou mpv en cours de fermeture
            try:
                state = self.player.get_property("demuxer-cache-state")
                if isinstance(state, dict):
                    diagnostics["underrun"] = state.get("underrun")
            except (PlayerError, TypeError, ValueError):
                pass
            return sid, session, pos, dur, diagnostics

        from .workers import PollWorker, bind_worker

        w = PollWorker(fn)
        bind_worker(self, '_poll_worker', w)  # ref libérée au 'finished' réel
        w.done.connect(self._on_poll_done)
        w.failed.connect(lambda msg, sid=sid: self._on_playback_poll_error(RuntimeError(msg), sid=sid))
        w.start()

    def _on_playback_poll_error(self, exc: Exception, sid: str | None = None) -> None:
        """Traite les erreurs du keepalive sans les avaler ni spammer le log."""
        if not self.session_id:
            self._clear_resume_preheat()
            return
        if sid is not None and sid != self.session_id:
            log.debug("play: erreur poll perimee ignoree (session %s != %s)", sid, self.session_id)
            return
        if getattr(exc, "status", None) == 404:
            log.warning("play: session %s expiree cote daemon — etat local nettoye", self.session_id)
            self._clear_resume_preheat()
            self.session_id = None
            self._status_timer.stop()
            self.mini.set_reopen_enabled(False)
            self.notify(tr("play.session_expired"), "error")
            return
        message = str(exc)
        if message != self._last_poll_error:
            log.warning("play: poll status echoue pour %s: %s", self.session_id, message)
            self._last_poll_error = message

    def _on_poll_done(self, payload) -> None:
        if not self.session_id:
            self._clear_resume_preheat()
            return
        diagnostics = {}
        sid = self.session_id
        if len(payload) in (4, 5):
            sid, session, pos, dur = payload[:4]
            if len(payload) == 5:
                diagnostics = payload[4]
            if sid != self.session_id:
                log.debug("play: poll perime ignore (session %s != %s)", sid, self.session_id)
                return
        else:
            # Format historique à 3 éléments pour les appelants directs existants.
            session, pos, dur = payload
        if isinstance(session, DaemonError):
            self._on_playback_poll_error(session)
            return
        self._last_poll_error = None
        if not self.player.is_playing():
            self._clear_resume_preheat()
            code = getattr(self.player, "exit_code", lambda: None)()
            if code is not None and code != 0:
                # Mort anormale : inutile de conserver/poller cette session.
                log.warning("play: lecteur mort (exit=%s) — session %s abandonnee, arret du poll",
                            code, self.session_id)
                self.session_id = None
                self._status_timer.stop()
                self.mini.set_reopen_enabled(False)
                return
            # Quit propre (0) ou stop() volontaire (None) : session conservée pour
            # « réouvrir ». Ne jamais tomber dans record_play ci-dessous : pos/dur
            # sont à 0 et le buffer daemon à 100 % produirait un ratio 1.0 fictif.
            if not self.mini.reopen_btn.isEnabled():
                log.info("play: lecteur ferme (exit=%s) — session %s conservee pour reouverture",
                         code, self.session_id)
            self.mini.set_reopen_enabled(True)
            return
        if self._preheat_sid is not None:
            self._poll_resume_preheat(sid, diagnostics)
            return
        now = time.monotonic()
        if now - self._last_playback_log >= 6.0:
            self._last_playback_log = now
            cache = diagnostics.get("cache_seconds")
            paused_for_cache = diagnostics.get("paused_for_cache")
            cache_txt = f"{cache:.1f}s" if isinstance(cache, (int, float)) else "?"
            paused_txt = str(paused_for_cache) if paused_for_cache is not None else "?"
            log.info(
                "play: live sid=%s pos=%.1f/%.1f cache=%s paused_for_cache=%s buffer=%.0f%% rate=%s peers=%s seeds=%s state=%s",
                self.session_id, pos, dur, cache_txt, paused_txt,
                float(session.get("buffer_progress", 0) or 0),
                int(session.get("download_rate", 0) or 0),
                int(session.get("peers", 0) or 0),
                int(session.get("seeds", 0) or 0),
                session.get("state"),
            )
        percent = float(session.get("buffer_progress", 0) or 0)
        if self.current is not None:
            self.downloads.update_playback_detail(session, pos, dur, self._sub_state_label())
            rate = int(session.get("download_rate", 0) or 0)
            peers = int(session.get("peers", 0) or 0)
            self.mini.set_dl_info(tr("downloads.mini.info").format(
                pct=int(round(percent)), rate=format_size(rate), peers=peers))
            self.mini.set_subtitle_state(self._sub_state_label() if self._sub_path is not None else "")
        if dur > 0:
            if pos / dur >= 0.98 and self.current is not None and not self._watched_marked:
                # épisode terminé : marqué vu au niveau œuvre (une seule fois par lecture)
                key = self._media_key_of(self.current)
                season = self.current.extra.get("season")
                episode = self.current.extra.get("episode")
                if key and season is not None and episode is not None:
                    self.library.mark_episode_watched(key, int(season), int(episode))
                self._watched_marked = True
            if (self.settings.auto_next_episode and pos / dur >= 0.98
                    and self.current is not None and not self._auto_next_fired):
                self._auto_next_fired = True
                self._try_auto_next_episode()
        if self.current is not None:
            # position reelle de lecture mpv (pos/dur), pas le buffering daemon
            ratio = pos / dur if dur > 0 else percent / 100
            extra = {"duration": dur} if dur > 0 else {}
            key = self._media_key_of(self.current)
            if key:
                extra["work_key"] = key
                ce = self.current.extra if isinstance(self.current.extra, dict) else {}
                # métadonnées de l'œuvre pour que l'historique/reprise retrouve la fiche
                # (poster/kind/ids) même si la lecture vient d'un torrent brut (constat #4)
                extra["title"] = ce.get("show_title") or ce.get("series_title") or self.current.title
                extra["kind"] = normalize_media_type(self.current.media_type)
                if ce.get("tmdb_id"):
                    extra["tmdb_id"] = int(ce["tmdb_id"])
                if ce.get("poster") or ce.get("image"):
                    extra["poster"] = ce.get("poster") or ce.get("image")
                if self.current.extra.get("season") is not None:
                    extra["season"] = self.current.extra["season"]
                if self.current.extra.get("episode") is not None:
                    extra["episode"] = self.current.extra["episode"]
            self.library.record_play(self.current.uri, self.current.title, ratio, extra=extra or None)

    def _resolve_next_stream(self, tmdb_id: int, title: str, season: int, episode: int,
                             seasons: list | None = None, show: dict | None = None,
                             autoplay: bool = False) -> TorrentResult | None:
        """Stream d'un épisode : requête structurée d'abord, puis fallback multi-queries
        (SxxEyy + numéro absolu + titres alternatifs original/EN) — partagé par le bouton
        « épisode suivant » de la bibliothèque ET l'auto-next (constat #5).
        autoplay=True (auto-next) : applique pick_autoplay_stream — jamais de lecture
        automatique d'un torrent hors-sujet, même avec le bon marqueur SxxEyy."""
        streams = self.client.streams(tmdb_id, "episode", season, episode, title=title)
        if not streams:
            from ..episode_queries import absolute_episode_number, alt_titles_for

            if seasons is None:
                show = self.client.show(tmdb_id)
                seasons = show.get("seasons", []) if isinstance(show, dict) else []
            absolute = absolute_episode_number(seasons, season, episode)
            en_alt = None
            try:
                en = self.client.show(tmdb_id, lang="en")
                if isinstance(en, dict) and en.get("title"):
                    en_alt = {"title_english": en["title"]}
            except DaemonError:
                pass
            alt = alt_titles_for(title, show, en_alt)
            streams = self.client.streams_progressive_multi(title, season, episode,
                                                            alt_titles=alt, absolute=absolute)
        if autoplay:
            from ..daemon.client import pick_autoplay_stream

            return pick_autoplay_stream(streams, title, season, episode)
        return streams[0] if streams else None

    def _play_next_episode(self, work: dict) -> None:
        """Lance le premier stream du prochain épisode non vu d'une œuvre suivie."""
        key = work.get("work_key") or ""
        tmdb_id = int(work.get("tmdb_id") or 0)
        title = work.get("title") or ""

        def fn(progress_cb=lambda s: None):
            nonlocal tmdb_id
            # sans tmdb_id (ex. vieille œuvre anilist: legacy non migrée) : pas de
            # résolution par titre depuis 2026-12-17 -> erreur explicite, pas de plantage
            if not tmdb_id:
                return ({"error": "no_tmdb"}, None)  # _PlayWorker déballe un couple (constat #2)
            seasons = work.get("seasons")  # en cache si la vue les a déjà calculées
            show = None
            if seasons is None:
                show = self.client.show(tmdb_id)
                seasons = show.get("seasons", []) if isinstance(show, dict) else []
            nxt = self.library.next_unwatched_episode(key, seasons)
            if nxt is None:
                return (None, None)
            season, episode = nxt
            stream = self._resolve_next_stream(tmdb_id, title, season, episode, seasons=seasons, show=show)
            if stream is not None and isinstance(stream.extra, dict):
                stream.extra.setdefault("season", season)
                stream.extra.setdefault("episode", episode)
            return (stream, None)

        worker = _PlayWorker(fn)
        worker.done.connect(lambda result, _sub: self._on_next_episode_result(result, title))
        worker.failed.connect(lambda msg: self.notify(tr("toast.play_failed").format(message=msg), "error"))
        self._auto_next_worker = worker  # réutilise le slot d'arrêt des workers de lecture
        worker.start()

    def _on_next_episode_result(self, result, title: str) -> None:
        if isinstance(result, dict) and result.get("error") == "no_tmdb":
            self.notify(tr("library.toast.no_tmdb").format(title), "info")
        elif result is not None:
            self._play(result)
        else:
            self.notify(tr("library.toast.all_watched").format(title), "info")

    def _try_auto_next_episode(self) -> None:
        """Auto-next depuis le média EN COURS (self.current), pas depuis la fiche
        affichée (qui peut être une autre œuvre après une lecture lancée depuis la
        bibliothèque — constat #5). Utilise le même fallback multi-queries que le
        bouton « épisode suivant »."""
        cur = self.current
        if cur is None:
            return
        extra = cur.extra if isinstance(cur.extra, dict) else {}
        season, episode = extra.get("season"), extra.get("episode")
        tmdb_id = int(extra.get("tmdb_id") or 0)
        if season is None or episode is None or not tmdb_id:
            return
        season, episode = int(season), int(episode) + 1
        title = extra.get("show_title") or extra.get("series_title") or cur.title

        def fn(progress_cb=lambda s: None):
            stream = self._resolve_next_stream(tmdb_id, title, season, episode, autoplay=True)
            if stream is not None and isinstance(stream.extra, dict):
                stream.extra.setdefault("season", season)
                stream.extra.setdefault("episode", episode)
            return (stream, None)

        worker = _PlayWorker(fn)
        worker.done.connect(lambda result, _sub: self._play(result) if result is not None else None)
        worker.failed.connect(lambda msg: self.notify(tr("toast.play_failed").format(message=msg), "error"))
        self._auto_next_worker = worker
        worker.start()

    def _on_stop(self, _info_hash: str | None = None) -> None:
        """Arrêt complet : stop_playback côté daemon + kill du lecteur + mini masquée."""
        self._clear_resume_preheat()
        self._status_timer.stop()
        if self._sub_timer is not None:
            self._sub_timer.stop()
        if self.session_id:
            try:
                self.client.stop_playback(self.session_id)
            except DaemonError:
                pass
            self.session_id = None
        self.player.stop()
        self.mini.set_reopen_enabled(False)
        self.mini.setVisible(False)
        self.statusBar().showMessage(tr("play.stopped"))
        self.current = None

    # alias pour le signal stop_playback(info_hash) de la vue téléchargements
    _stop_session = _on_stop

    def _reopen_player(self, _info_hash: str | None = None) -> None:
        """Relance mpv sur le stream_url de la session daemon (toujours vivante
        après un kill), à la position de reprise connue."""
        if not self.session_id or self.current is None:
            return
        log.info("play: reouverture demandee (session %s)", self.session_id)
        try:
            session = self.client.playback_status(self.session_id, fast=True)
        except DaemonError as exc:
            if getattr(exc, "status", None) == 404:
                log.warning("play: session %s expiree cote daemon — etat local nettoye", self.session_id)
                self.session_id = None
                self._status_timer.stop()
                self.mini.set_reopen_enabled(False)
                self.notify(tr("play.session_expired"), "error")
            else:
                log.warning("play: status de reouverture impossible pour %s: %s", self.session_id, exc)
                self.notify(tr("play.no_stream_body"), "error")
            return
        stream_url = session.get("stream_url")
        if not stream_url:
            self.notify(tr("play.no_stream_body"), "error")
            return
        self._clear_resume_preheat()
        start_percent = resume_percent(self.library, self.current.uri)
        preheat = self._resume_preheat_enabled(start_percent)
        play_kwargs = {"start_paused": True} if preheat else {}
        try:
            self.player.play(stream_url, self._sub_path, start_percent,
                             subtitle_lang=self.settings.subtitle_language, **play_kwargs)
        except PlayerError as exc:
            warn(self, tr("player.error_title"), str(exc))
            return
        self.mini.set_reopen_enabled(False)
        self.mini.show_track(self.current.title)
        if preheat:
            self._begin_resume_preheat(self.session_id)
        self._status_timer.start()
        if not preheat:
            self.notify(tr("toast.play_started").format(title=self.current.title), "success")

    def _kill_player(self, _info_hash: str | None = None) -> None:
        """Ferme UNIQUEMENT le lecteur externe : la session daemon reste vivante,
        le stream reste bufferisé et le lecteur peut être réouvert. Le poll continue
        comme keepalive, sinon le reaper daemon supprime la session après 60 s."""
        log.info("play: fermeture volontaire du lecteur — session %s conservee", self.session_id)
        self.player.stop()
        self._clear_resume_preheat()
        if self.session_id:
            self._status_timer.start()
        self.mini.set_reopen_enabled(bool(self.session_id))
        self.statusBar().showMessage(tr("play.player_closed"))
        self.notify(tr("toast.player_closed"), "info")

    def _show_playback_in_downloads(self) -> None:
        """Bascule sur la vue téléchargements et sélectionne la ligne du média en cours."""
        self._switch_stack(self.stack.indexOf(self.downloads))
        self.downloads.refresh()
        if self.current is not None:
            info_hash = str(self.current.extra.get("info_hash") or "")
            self.downloads.select_torrent(info_hash)

    def _sub_state_label(self) -> str:
        """État lisible des sous-titres pour le panneau détail."""
        if self._sub_path is not None:
            return Path(self._sub_path).stem.split(".")[-1].upper()
        if self._sub_thread is not None and self._sub_thread.is_alive():
            return tr("toast.subtitle_searching")
        if self._sub_candidates:
            return tr("subtitle.pick.title")
        return "-"

    def _on_sub_candidates(self, candidates: list) -> None:
        """Slot UI : 0 candidat -> toast ; 1 -> téléchargement direct (auto) ;
        2+ -> picker trié par pertinence."""
        if not candidates:
            self.notify(tr("toast.subtitle_none"), "info")
            return
        if len(candidates) == 1:
            self._download_chosen_job(candidates[0])
            return
        from .subtitle_dialog import SubtitlePickerDialog

        dlg = SubtitlePickerDialog(candidates, self)
        dlg.raise_()
        dlg.activateWindow()  # la fenêtre mpv peut avoir pris le focus
        if not dlg.exec():
            return  # annulé : aucun sous-titre
        chosen, remember = dlg.selected()
        if remember:
            self.settings.ask_subtitle_language = False
            from ..config import save_settings

            save_settings(self.settings)
        if chosen is not None:
            self._download_chosen_job(chosen)

    def _download_chosen_job(self, sub) -> None:
        """Télécharge le sous-titre choisi en arrière-plan ; _poll_subtitle
        l'ajoutera à chaud (sub-add) dès qu'il est prêt."""
        result = self.current
        if result is None:
            return
        sub_cancel = self._sub_cancel

        def job():
            p = download_chosen(sub, result.title, Path(default_config_dir() / "subtitles"))
            if not sub_cancel.is_set():
                self._sub_path = p

        threading.Thread(target=job, daemon=True).start()
        if self.player.is_playing():
            if self._sub_timer is None:
                self._sub_timer = QTimer(self)
                self._sub_timer.setInterval(500)
                self._sub_timer.timeout.connect(self._poll_subtitle)
            self._sub_timer.start()

    def _pick_subtitles_for_current(self, _info_hash: str | None = None) -> None:
        """Bouton « Choisir les sous-titres » de la vue téléchargements : rouvre le
        picker avec les derniers candidats trouvés (ou relance une recherche)."""
        if self._sub_candidates:
            from .subtitle_dialog import SubtitlePickerDialog

            dlg = SubtitlePickerDialog(self._sub_candidates, self)
            dlg.raise_()
            dlg.activateWindow()
            if dlg.exec():
                chosen, remember = dlg.selected()
                if remember:
                    self.settings.ask_subtitle_language = False
                    from ..config import save_settings

                    save_settings(self.settings)
                if chosen is not None:
                    self._download_chosen_job(chosen)


    def _propagate_theme(self, theme: str, accent: str | None = None) -> None:
        """Propagates the theme (et l'accent) to every widget that paints pixmaps (cards, placeholders, hero).
        Dark est le seul thème depuis 2026-12-13 : toute autre valeur est normalisée."""
        if theme != "dark":
            theme = "dark"
        self.sidebar.set_theme(theme)
        if self.titlebar is not None:
            self.titlebar.set_theme(theme, accent)
        self.detail_page.set_theme(theme)
        self.mini.set_theme(theme)
        self.toasts.set_theme(theme)
        self.search_tab.set_theme(theme)
        self.films.set_theme(theme)
        self.series.set_theme(theme)
        self.anime_tab.set_theme(theme)
        self.library_view.set_theme(theme)
        self._mini_thumbs.set_theme(theme)

    def _apply_settings(self) -> None:
        """Applique les réglages modifiés dans l'onglet Paramètres à la volée."""

        from ..i18n import set_language
        from .theme import stylesheet

        set_language(self.settings.language)
        self.client.set_lang(self.settings.language)  # titres/synopsis TMDB dans la langue de l'UI
        self.anime_tab.set_origins(list(getattr(self.settings, "anime_tmdb_origins", ["FR"])))
        QApplication.instance().setStyleSheet(
            stylesheet(self.settings.theme, self.settings.accent_color, self.settings.density, self.settings.tv_mode,
                       reduce_motion=self.settings.reduce_motion, mica=self._mica,
                       text_scale=self.settings.text_scale)
        )
        from .motion import set_reduce_motion

        set_reduce_motion(self.settings.reduce_motion)
        self._propagate_theme(self.settings.theme, self.settings.accent_color)
        self.busy_spinner.set_color(tokens(self.settings.theme, self.settings.accent_color)["accent_text"])
        self.sidebar.retranslate(tr)
        try:
            save_settings(self.settings, default_config_dir() / "settings.json")
        except OSError:
            pass
