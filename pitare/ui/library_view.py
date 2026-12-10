"""Vue Bibliothèque : sections à cartes — En cours, Favoris, Suivi, Historique.

Les entrées sont des œuvres (media_key) stockées dans Library.works, plus
l'historique brut des lectures récentes. Cartes poster façon catalogue.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..config import default_config_dir
from ..daemon.client import TorrentResult
from ..i18n import tr
from ..library import Library
from . import icons as ui_icons
from .empty_state import ICON_COLOR
from .thumbnails import CARD_SIZE, ThumbnailLoader, compose_card, placeholder_pixmap

SECTION_KEYS = ("ongoing", "favorites", "tracking", "history")


class LibraryView(QWidget):
    play_requested = Signal(object)  # TorrentResult (reprise de lecture)
    open_media = Signal(object)  # dict work -> fiche média de MainWindow
    next_episode_requested = Signal(object)  # dict work -> lecture de l'épisode suivant

    def __init__(self, library: Library) -> None:
        super().__init__()
        self.library = library
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs")
        self.loader.loaded.connect(self._on_thumbnail)
        self._thumb_items: dict[str, QListWidgetItem] = {}
        self._seasons_cache: dict[str, list[dict]] = {}  # media_key -> saisons TMDB
        self.destroyed.connect(self.loader.stop)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll, 1)

        self.container = QWidget()
        self.body = QVBoxLayout(self.container)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(20)
        self.scroll.setWidget(self.container)

        self.sections: dict[str, QListWidget] = {}
        self._section_blocks: dict[str, QWidget] = {}
        for key in SECTION_KEYS:
            block, grid = self._make_section(key)
            self.sections[key] = grid
            self._section_blocks[key] = block
            self.body.addWidget(block)
        self.body.addStretch(1)

        # état vide global
        self.empty_wrap = QWidget()
        ew = QVBoxLayout(self.empty_wrap)
        ew.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ew.setSpacing(8)
        eic = QLabel()
        eic.setPixmap(ui_icons.pixmap("bookmark", 48, ICON_COLOR))
        eic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ew.addWidget(eic)
        self.empty_label = QLabel(tr("library.empty"))
        self.empty_label.setObjectName("empty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ew.addWidget(self.empty_label)
        layout.addWidget(self.empty_wrap, 1)

        self.refresh()

    # --- structure -------------------------------------------------------------

    def _make_section(self, key: str) -> tuple[QWidget, QListWidget]:
        block = QWidget()
        bl = QVBoxLayout(block)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(8)
        header = QHBoxLayout()
        title = QLabel(tr(f"library.section.{key}"))
        title.setObjectName("sectionTitle")
        header.addWidget(title)
        header.addStretch(1)
        bl.addLayout(header)
        grid = QListWidget()
        grid.setObjectName("cardGrid")
        grid.setViewMode(QListWidget.ViewMode.IconMode)
        grid.setDragDropMode(QListWidget.DragDropMode.NoDragDrop)  # les cartes ne se deplacent pas
        grid.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # pas de hauteur fixe : la grille grandit dans le QScrollArea global (toutes les cartes visibles)
        grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        grid.setIconSize(CARD_SIZE)
        grid.setSpacing(16)
        grid.setWordWrap(True)
        grid.setMinimumHeight(CARD_SIZE.height() + 24)
        grid.clicked.connect(lambda _idx, g=grid: self._on_card_clicked(g))
        grid.itemActivated.connect(lambda _it, g=grid: self._on_card_clicked(g))  # Entrée clavier
        grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        grid.customContextMenuRequested.connect(lambda pos, g=grid: self._show_context_menu(g, pos))
        bl.addWidget(grid)
        return block, grid

    # --- contenu ---------------------------------------------------------------

    def _entries(self) -> dict[str, list[dict]]:
        works = self.library.works()
        ongoing = [w for w in works if w.get("last_uri") and 0 < float(w.get("last_progress") or 0) < 1]
        favorites = [w for w in works if w.get("favorite")]
        tracking = [w for w in works if w.get("tracking")]
        history = []
        for e in self.library.history():
            history.append({"media_key": e.get("media_key", ""), "title": e.get("title", e.get("uri", "")),
                            "uri": e.get("uri", ""), "progress": e.get("progress", 0),
                            "updated": e.get("updated", 0), "kind": "history"})
        return {"ongoing": ongoing, "favorites": favorites, "tracking": tracking, "history": history}

    def refresh(self) -> None:
        entries = self._entries()
        for key, grid in self.sections.items():
            grid.clear()
            self._thumb_items.clear()
            for w in entries[key]:
                self._add_card(grid, w)
            block = self._section_blocks[key]
            block.setVisible(bool(entries[key]))
        has = any(entries.values())
        self.empty_wrap.setVisible(not has)
        self.scroll.setVisible(has)

    def _add_card(self, grid: QListWidget, w: dict) -> None:
        item = QListWidgetItem()
        item.setSizeHint(CARD_SIZE + QSize(4, 4))
        item.setData(Qt.ItemDataRole.UserRole, w)
        title = w.get("last_title") or w.get("title") or w.get("media_key", "?")
        item.setToolTip(title)
        grid.addItem(item)
        key = w.get("media_key") or title
        self._thumb_items[key] = item
        badge = ""
        progress = -1.0
        if w.get("kind") == "history":
            prog = float(w.get("progress") or 0)
            badge = f"{prog * 100:.0f}%"
            if 0 < prog < 1:
                progress = prog
        elif 0 < float(w.get("last_progress") or 0) < 1:
            progress = float(w["last_progress"])
            badge = f"{progress * 100:.0f}%"
        w["_badge"] = badge
        w["_progress"] = progress
        item.setIcon(compose_card(placeholder_pixmap(title), title, badge, progress=progress))
        url = w.get("poster") or w.get("image")
        if url:
            self.loader.request(key, url, title)

    # --- actions ---------------------------------------------------------------

    def _current_work(self, grid: QListWidget) -> dict | None:
        item = grid.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _work_torrent(self, w: dict) -> TorrentResult:
        return TorrentResult(
            title=w.get("last_title") or w.get("title") or "",
            uri=w.get("last_uri") or w.get("uri") or "",
            media_type=w.get("kind") or "movie",
            extra={"media_key": w.get("media_key", ""), "local": True,
                   "season": w.get("last_season"), "episode": w.get("last_episode"),
                   "tmdb_id": w.get("tmdb_id") or 0, "anilist_id": w.get("anilist_id") or 0},
        )

    def _play_card(self, item: QListWidgetItem) -> None:
        w = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not w:
            return
        if w.get("last_uri") or w.get("uri"):
            self.play_requested.emit(self._work_torrent(w))
        else:
            self.open_media.emit(w)

    def _on_card_clicked(self, grid: QListWidget) -> None:
        """Clic carte : reprise si l'œuvre a une lecture en cours, sinon fiche média."""
        w = self._current_work(grid)
        if not w:
            return
        if w.get("last_uri") or w.get("uri"):
            self.play_requested.emit(self._work_torrent(w))
        else:
            self.open_media.emit(w)

    # --- épisode suivant / menu contextuel -------------------------------------

    def _next_episode_of(self, w: dict) -> tuple[int, int] | None:
        key = w.get("media_key") or ""
        seasons = self._seasons_cache.get(key)
        if seasons is None:
            return None
        return self.library.next_unwatched_episode(key, seasons)

    def _request_next_episode(self, grid: QListWidget) -> None:
        w = self._current_work(grid)
        if w and self._next_episode_of(w) is not None:
            self.next_episode_requested.emit(w)

    def _remove_favorite(self, grid: QListWidget) -> None:
        w = self._current_work(grid)
        if w:
            self.library.set_favorite(w.get("media_key", ""), False)
            self.refresh()

    def _untrack(self, grid: QListWidget) -> None:
        w = self._current_work(grid)
        if w:
            self.library.set_tracking(w.get("media_key", ""), False)
            self.refresh()

    def _delete_card(self, grid: QListWidget) -> None:
        """Supprime la carte : l'œuvre (+ son historique) ou l'entrée d'historique seule."""
        w = self._current_work(grid)
        if not w:
            return
        from PySide6.QtWidgets import QMessageBox

        if w.get("kind") == "history" and w.get("uri"):
            msg = tr("confirm.delete_history")
        else:
            msg = tr("confirm.delete_work").format(title=w.get("title") or w.get("media_key") or "")
        if (
            QMessageBox.question(
                self, tr("confirm.title"), msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        if w.get("kind") == "history" and w.get("uri"):
            self.library.remove_history_entry(w["uri"])
        else:
            self.library.remove_work(w.get("media_key", ""))
        self.refresh()

    def _show_context_menu(self, grid: QListWidget, pos) -> None:
        w = self._current_work(grid)
        if not w:
            return
        menu = QMenu(self)
        if w.get("last_uri") or w.get("uri"):
            menu.addAction(tr("library.ctx.resume"), lambda: self.play_requested.emit(self._work_torrent(w)))
        if self._next_episode_of(w) is not None:
            menu.addAction(tr("library.ctx.next_episode"), lambda: self._request_next_episode(grid))
        menu.addAction(tr("library.ctx.open"), lambda: self.open_media.emit(w))
        if w.get("favorite"):
            menu.addAction(tr("library.ctx.remove_fav"), lambda: self._remove_favorite(grid))
        if w.get("tracking"):
            menu.addAction(tr("library.ctx.untrack"), lambda: self._untrack(grid))
        menu.addSeparator()
        menu.addAction(tr("library.ctx.delete"), lambda: self._delete_card(grid))
        menu.exec(grid.viewport().mapToGlobal(pos))

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        item = self._thumb_items.get(key)
        if item is None:
            return
        w = item.data(Qt.ItemDataRole.UserRole)
        title = w.get("last_title") or w.get("title") or "?"
        item.setIcon(compose_card(pix, title, w.get("_badge") or "", progress=float(w.get("_progress") or -1.0)))
