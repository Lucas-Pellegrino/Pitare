"""Command palette (Ctrl+K) : recherche live + actions rapides, style Raycast/Linear.

Overlay modal centré : champ en haut, résultats live en dessous (debounce 300 ms).
La recherche réutilise les workers de SearchTab (tmdb / anime / torrents bruts) +
les entrées locales de la bibliothèque. ↑/↓ + Entrée pour choisir, Échap pour fermer.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

from ..daemon.client import TorrentResult
from ..i18n import tr
from . import icons as ui_icons
from .empty_state import ICON_COLOR
from .search_tab import _SearchWorker
from .theme import apply_dialog_shadow

# kinds d'items : "media" (fiche), "torrent" (lecture directe), "all" (voir tous les résultats), "action"
GOTO_ACTIONS = ("search", "films", "series", "anime", "downloads", "library", "settings")
GOTO_ROWS = {"search": 0, "films": 1, "series": 2, "anime": 3, "downloads": 4, "library": 5, "settings": 6}


class CommandPalette(QDialog):
    def __init__(self, main) -> None:
        super().__init__(main)
        self.main = main
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        # win32 : fond translucide -> le Mica de la fenêtre principale transparaît (effet acrylic)
        import sys

        if sys.platform.startswith("win"):
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setObjectName("commandPalette")
        apply_dialog_shadow(self)
        self.resize(640, 460)

        v = QVBoxLayout(self)
        v.setContentsMargins(16, 16, 16, 16)
        v.setSpacing(12)

        row = QHBoxLayout()
        row.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(ui_icons.pixmap("search", 16, ICON_COLOR))
        row.addWidget(ic)
        self.edit = QLineEdit()
        self.edit.setObjectName("paletteInput")
        self.edit.setPlaceholderText(tr("palette.placeholder"))
        self.edit.setClearButtonEnabled(True)
        row.addWidget(self.edit, 1)
        hint = QLabel("Ctrl+K")
        hint.setObjectName("subtitle")
        row.addWidget(hint)
        v.addLayout(row)

        self.list = QListWidget()
        self.list.setObjectName("paletteList")
        v.addWidget(self.list, 1)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(300)
        self._debounce.timeout.connect(self._run_search)
        self.edit.textChanged.connect(lambda _t: self._debounce.start())
        self.edit.returnPressed.connect(self._on_return)
        self.list.itemActivated.connect(self._on_activated)
        self.list.itemClicked.connect(self._on_activated)

        self._workers: dict[str, _SearchWorker] = {}
        self._graveyard: list = []
        self._items: list[tuple[str, object]] = []

        self._populate_actions()
        self.edit.setFocus()

    # --- contenu ---------------------------------------------------------------

    def _clear_results(self) -> None:
        self.list.clear()
        self._items = []

    def _add_item(self, kind: str, payload, label: str, sub: str = "") -> None:
        item = QListWidgetItem()
        text = label if not sub else f"{label}  —  {sub}"
        item.setText(text)
        item.setData(Qt.ItemDataRole.UserRole, (kind, payload))
        item.setSizeHint(QSize(0, 40))
        self.list.addItem(item)
        self._items.append((kind, payload))

    def _populate_actions(self) -> None:
        """Actions récentes + actions rapides affichées quand la requête est vide."""
        self._clear_results()
        recents = getattr(self.main.settings, "recent_actions", []) or []
        if recents:
            header = QListWidgetItem()
            header.setFlags(Qt.ItemFlag.NoItemFlags)
            header.setSizeHint(QSize(0, 28))
            lbl = QLabel(tr("palette.section.recent"))
            lbl.setObjectName("paletteHeader")
            self.list.addItem(header)
            self.list.setItemWidget(header, lbl)
            for action, arg in recents:
                label = self._action_label(action, arg)
                if label:
                    self._add_item("action", (action, arg), label)
        header = QListWidgetItem()
        header.setFlags(Qt.ItemFlag.NoItemFlags)
        header.setSizeHint(QSize(0, 28))
        lbl = QLabel(tr("palette.section.actions"))
        lbl.setObjectName("paletteHeader")
        self.list.addItem(header)
        self.list.setItemWidget(header, lbl)
        entries = self.main.library.resumable_entries()
        if entries:
            e = entries[0]
            self._add_item("action", ("resume", e), tr("palette.action.resume"), str(e.get("title", "")))
        for key in GOTO_ACTIONS:
            self._add_item("action", ("goto", key), tr(f"palette.action.goto.{key}"))
        if self.main.queue:
            self._add_item("action", ("clear_queue", None), tr("palette.action.clear_queue"))

    # --- recherche live ----------------------------------------------------------

    def _run_search(self) -> None:
        query = self.edit.text().strip()
        # annule les workers en cours (graveyard : refs gardées jusqu'au finished)
        for w in list(self._workers.values()):
            w.cancelled = True
            w.finished.connect(lambda w=w: self._drop(w))
            self._graveyard.append(w)
        self._workers.clear()
        if not query:
            self._populate_actions()
            return
        self._clear_results()
        # résultats locaux immédiats
        for r in self.main._local_results_for(query):
            self._add_item("torrent" if r.uri else "media", r, r.title, tr("search.local.chip"))
        # workers daemon (tmdb / anime / torrents bruts)
        self._spawn("tmdb", _SearchWorker(lambda: self.main.client.search(query)))
        self._spawn("anime", _SearchWorker(lambda: self.main.search_tab._fetch_anime(query)))
        self._spawn_raw(query)
        # entrée « voir tous les résultats » en dernier
        self._add_item("all", query, tr("palette.all_results"), query)

    def _spawn(self, key: str, worker: _SearchWorker) -> None:
        worker.done.connect(lambda res, k=key: self._on_done(k, res))
        worker.failed.connect(lambda msg, k=key: None)
        self._workers[key] = worker
        worker.start()

    def _spawn_raw(self, query: str) -> None:
        worker = None

        def fn():
            return self.main.client.search_torrents(
                query,
                progress_cb=lambda d, t, waiting: worker.progress.emit(d, t, waiting) if worker else None,
            )

        worker = _SearchWorker(fn)
        worker.partial.connect(lambda res: self._on_partial(res))
        worker.done.connect(lambda res: self._on_done("raw", res))
        worker.failed.connect(lambda msg: None)
        self._workers["raw"] = worker
        worker.start()

    def _on_partial(self, partial: list) -> None:
        for r in partial:
            if isinstance(r, TorrentResult):
                self._add_item("torrent", r, r.title, tr("palette.torrent.sub").format(q=r.quality or "-", n=r.seeders))

    def _on_done(self, key: str, results: list) -> None:
        self._workers.pop(key, None)
        for r in results or []:
            if not isinstance(r, TorrentResult):
                continue
            if key == "raw":
                self._add_item("torrent", r, r.title, tr("palette.torrent.sub").format(q=r.quality or "-", n=r.seeders))
            else:
                self._add_item("media", r, r.title, str(r.extra.get("year") or r.media_type or ""))

    def _drop(self, w) -> None:
        if w in self._graveyard:
            self._graveyard.remove(w)

    # --- activation ----------------------------------------------------------------

    def _current(self) -> tuple[str, object] | None:
        item = self.list.currentItem()
        if item is None:
            return None
        data = item.data(Qt.ItemDataRole.UserRole)
        return data if isinstance(data, tuple) else None

    def _on_return(self) -> None:
        self._on_activated(self.list.currentItem())

    def _on_activated(self, item) -> None:
        if item is None:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, tuple):
            return
        kind, payload = data
        if kind == "media":
            self.accept()
            self.main._show_detail(payload)
        elif kind == "torrent":
            self.accept()
            self.main._play(payload)
        elif kind == "all":
            query = str(payload)
            self.accept()
            self.main.sidebar.set_current(0)
            self.main.search_tab.run_search(query, local=self.main._local_results_for(query))
        elif kind == "action":
            self._run_action(payload)
            self.accept()

    def _action_label(self, action, arg) -> str:
        if action == "goto":
            return tr(f"palette.action.goto.{arg}")
        if action == "clear_queue":
            return tr("palette.action.clear_queue")
        if action == "resume":
            title = arg.get("title", "") if isinstance(arg, dict) else ""
            return tr("palette.action.resume") + (f" — {title}" if title else "")
        return ""

    def _record_recent(self, action, arg) -> None:
        """Mémorise l'action exécutée (max 5, sans doublon) dans settings.recent_actions."""
        try:
            from ..config import default_config_dir, save_settings

            recents = [list(x) for x in (getattr(self.main.settings, "recent_actions", []) or [])]
            entry = [action, arg]
            recents = [e for e in recents if not (e[0] == action and e[1] == arg)]
            recents.insert(0, entry)
            del recents[5:]
            self.main.settings.recent_actions = recents
            save_settings(self.main.settings, default_config_dir() / "settings.json")
        except Exception:
            pass  # un setting ne doit jamais casser la palette

    def _run_action(self, payload) -> None:
        action, arg = payload
        if action == "resume":
            self.main._play_entry(arg)
        elif action == "goto":
            self.main.sidebar.set_current(GOTO_ROWS[arg])
        elif action == "clear_queue":
            self.main._clear_queue()
        self._record_recent(action, arg)

    # --- géométrie ----------------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # centrée sur la fenêtre principale
        parent = self.parentWidget()
        if parent is not None:
            geo = parent.geometry()
            target_y = geo.center().y() - self.height() // 2 - 40
            self.move(geo.center().x() - self.width() // 2, target_y)
            # apparition en glissé depuis le haut (pop_in, OutCubic) — offscreen/reduce_motion : direct
            from . import motion

            self._palette_anims = getattr(self, "_palette_anims", [])
            motion.slide_down_from_top(self, target_y, from_dy=-16, keep=self._palette_anims)
