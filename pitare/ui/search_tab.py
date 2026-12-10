"""Onglet Recherche : TMDB -> grille de cartes (posters) -> page detail plein ecran ;
Providers (brut) -> liste triable paginee de torrents, clic = lecture directe.

Un QStackedWidget bascule entre la page resultats et la page detail
MediaDetailPage (film -> streams, serie -> saisons -> episodes -> streams).
Les recherches tournent dans un QThread (loader 'Recherche en cours') :
les providers mettent ~30 s, l'UI ne doit pas geler.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import default_config_dir
from ..daemon.client import DaemonError, ElementumClient, TorrentResult
from ..i18n import tr
from ..media import format_size
from .thumbnails import CARD_SIZE, ThumbnailLoader, compose_card, placeholder_pixmap

RAW_HEADER_KEYS = ["raw.col.title", "raw.col.quality", "raw.col.size", "raw.col.seeds", "raw.col.source"]
RAW_PAGE_SIZE = 50
# colonnes triables : index -> (champ, desc par defaut)
RAW_SORT_KEYS = {0: ("title", False), 1: ("quality", False), 2: ("size", True), 3: ("seeders", True), 4: ("source", False)}


class _SearchWorker(QThread):
    """Recherche dans un thread : les providers mettent ~30 s, l'UI ne doit pas geler.

    Annulation cooperative : poser `cancelled` -> le resultat est ignore a la fin
    (jamais de terminate() : unsafe sur un thread bloque dans un appel HTTP).
    """

    done = Signal(list)
    failed = Signal(str)
    progress = Signal(int, int, list)  # done, total, waiting (recherche brute NDJSON)
    partial = Signal(list)  # resultats partiels NDJSON (un event "streams" par provider)

    def __init__(self, fn) -> None:
        super().__init__()
        self._fn = fn
        self.cancelled = False

    def run(self) -> None:
        try:
            result = self._fn()
        except DaemonError as exc:
            if not self.cancelled:
                self.failed.emit(str(exc))
            return
        if not self.cancelled:
            self.done.emit(result)


class SearchTab(QWidget):
    play_requested = Signal(object)  # TorrentResult (stream) emis par la liste brute
    enqueue_requested = Signal(object)  # meme stream, pour la file d'attente
    open_media = Signal(object)  # TorrentResult (fiche media) -> page detail partagee de MainWindow

    def __init__(self, client: ElementumClient) -> None:
        super().__init__()
        self.client = client
        self.results: list[TorrentResult] = []
        self._local_results: list[TorrentResult] = []  # entrees bibliothèque (recherche globale)
        self._worker: _SearchWorker | None = None
        self._graveyard: list = []  # workers annules : on garde la reference jusqu'a leur fin reelle
        self.destroyed.connect(self.stop)  # jamais de QThread detruit en vol (abort du process)
        self._loading = False
        self.page = 0
        self._sort_col = -1
        self._sort_desc = False
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs")
        self.destroyed.connect(self.loader.stop)  # stoppe aussi les fetchs de vignettes en vol
        self.loader.loaded.connect(self._on_thumbnail)
        self._thumb_items: dict[str, object] = {}  # cle vignette -> item de la grille (O(1))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)

        # --- page resultats -------------------------------------------------
        results_page = QWidget()
        rlayout = QVBoxLayout(results_page)
        rlayout.setContentsMargins(0, 0, 0, 0)
        rlayout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        from . import icons as ui_icons
        from .empty_state import ICON_COLOR

        self.search_input = QLineEdit()
        self.search_input.setObjectName("searchInput")
        self.search_input.setPlaceholderText(tr("search.placeholder"))
        self.search_input.setClearButtonEnabled(True)
        self.search_input.addAction(
            ui_icons.icon("search", 16, ICON_COLOR),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        self.search_input.returnPressed.connect(self._on_search)
        bar.addWidget(self.search_input, 1)
        search_btn = QPushButton(tr("search.button"))
        search_btn.clicked.connect(self._on_search)
        bar.addWidget(search_btn)
        self.cancel_btn = QPushButton(tr("search.cancel"))
        self.cancel_btn.setObjectName("secondary")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._on_cancel)
        bar.addWidget(self.cancel_btn)
        self.mode_filter = QComboBox()
        self.mode_filter.addItems([tr("search.mode.tmdb"), tr("search.mode.providers")])
        self.mode_filter.currentIndexChanged.connect(self._on_mode_changed)
        bar.addWidget(self.mode_filter)
        self.type_filter = QComboBox()
        self.type_filter.addItems([tr("search.type.all"), tr("search.type.movie"), tr("search.type.show"), tr("search.type.tv")])
        self.type_filter.currentIndexChanged.connect(self._on_search)
        bar.addWidget(self.type_filter)
        self.count_label = QLabel("")
        self.count_label.setObjectName("subtitle")
        bar.addWidget(self.count_label)
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("searchProgress")
        self.progress_bar.setFixedWidth(220)
        self.progress_bar.setVisible(False)
        bar.addWidget(self.progress_bar)
        rlayout.addLayout(bar)

        self.raw_warning = QLabel(tr("search.raw.warning"))
        self.raw_warning.setObjectName("subtitle")
        self.raw_warning.setWordWrap(True)
        self.raw_warning.setVisible(False)
        rlayout.addWidget(self.raw_warning)

        # resultats : cards (TMDB) ou table (Providers)
        self.results_stack = QStackedWidget()
        rlayout.addWidget(self.results_stack, 1)

        self.grid = QListWidget()
        self.grid.setObjectName("cardGrid")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # la grille s'ajuste en largeur
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setIconSize(CARD_SIZE)
        self.grid.setSpacing(16)
        self.grid.setWordWrap(True)
        self.grid.doubleClicked.connect(self._on_open)  # clic simple = selection, double-clic = ouvrir
        self.results_stack.addWidget(self.grid)

        self.table = QTableWidget(0, len(RAW_HEADER_KEYS))
        self.table.setObjectName("rawTable")
        self.table.setHorizontalHeaderLabels([tr(k) for k in RAW_HEADER_KEYS])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setSortingEnabled(False)  # tri gere nous-memes (pagination)
        header = self.table.horizontalHeader()
        header.sectionClicked.connect(self._on_sort_header)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2, 3, 4):
            header.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.table.doubleClicked.connect(self._on_open)  # double-clic = lire
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_raw_context_menu)
        self.results_stack.addWidget(self.table)

        # pagination (mode Providers)
        self.pager_widget = QWidget()
        pager = QHBoxLayout(self.pager_widget)
        pager.setContentsMargins(0, 0, 0, 0)
        from . import icons as ui_icons
        from .empty_state import ICON_COLOR

        self.prev_btn = QPushButton(tr("pager.prev"))
        self.prev_btn.setObjectName("secondary")
        self.prev_btn.setIcon(ui_icons.icon("chevron-left", 14, ICON_COLOR))
        self.next_btn = QPushButton(tr("pager.next"))
        self.next_btn.setObjectName("secondary")
        self.next_btn.setIcon(ui_icons.icon("chevron-right", 14, ICON_COLOR))
        self.page_label = QLabel("")
        self.page_label.setObjectName("subtitle")
        self.prev_btn.clicked.connect(self._prev_page)
        self.next_btn.clicked.connect(self._next_page)
        pager.addStretch(1)
        pager.addWidget(self.prev_btn)
        pager.addWidget(self.page_label)
        pager.addWidget(self.next_btn)
        pager.addStretch(1)
        self.pager_widget.setVisible(False)
        rlayout.addWidget(self.pager_widget)

        from .empty_state import make_empty_box

        empty_box, self.empty_label, _hint = make_empty_box("search", tr("empty"), tr("search.empty.hint"))
        rlayout.addWidget(empty_box, 1)
        self.empty_box = empty_box
        self.results_stack.setVisible(False)

        self.stack.addWidget(results_page)

    def focus_search(self) -> None:
        self.search_input.setFocus()

    def run_search(self, query: str, local: list | None = None) -> None:
        """Lance une recherche depuis la barre globale de la fenetre principale.

        `local` : entrees de la bibliothèque (historique/favoris) dont le titre
        matche la requete — affichees en tête des résultats TMDB.
        """
        self._local_results = list(local or [])
        self.search_input.setText(query)
        self._on_search()

    @property
    def raw_mode(self) -> bool:
        return self.mode_filter.currentText() == tr("search.mode.providers")

    def _on_mode_changed(self) -> None:
        raw = self.raw_mode
        self.type_filter.setEnabled(not raw)
        self.raw_warning.setVisible(raw)
        self._on_search()

    def _on_search(self) -> None:
        query = self.search_input.text().strip()
        if not query or self._worker is not None and self._worker.isRunning():
            return
        if self.raw_mode:
            def fn(progress_cb=lambda *a: None, streams_cb=None):
                return self.client.search_torrents(query, progress_cb=progress_cb, streams_cb=streams_cb)
        else:
            media_type = self.type_filter.currentText()
            fn = lambda: self.client.search(query, None if media_type == tr("search.type.all") else media_type)
        self.page = 0
        self._sort_col = -1
        self._set_loading(True, tr("search.running"))
        worker = _SearchWorker(
            lambda: fn(progress_cb=self._emit_progress, streams_cb=(lambda s: worker.partial.emit(s))) if self.raw_mode else fn()
        )
        worker.done.connect(self._on_search_done)
        worker.failed.connect(self._on_search_failed)
        worker.progress.connect(self._on_progress)
        worker.partial.connect(self._on_partial)
        self._worker = worker
        worker.start()

    def _on_cancel(self) -> None:
        """Annule la recherche en cours (worker termine proprement, signaux deconnectes)."""
        w = self._worker
        if w is not None and w.isRunning():
            w.cancelled = True  # le resultat sera ignore quand le HTTP sera termine
            try:
                w.done.disconnect(self._on_search_done)
                w.failed.disconnect(self._on_search_failed)
                w.progress.disconnect(self._on_progress)
            except (TypeError, RuntimeError):
                pass
            # on garde la reference jusqu'a la fin reelle du thread (jamais de terminate)
            self._graveyard.append(w)
            w.finished.connect(lambda w=w: self._graveyard.remove(w) if w in self._graveyard else None)
        self._worker = None
        self._set_loading(False)
        self.empty_label.setText(tr("search.cancelled"))
        self.empty_box.setVisible(True)
        self.results_stack.setVisible(False)
        self.count_label.setText("")

    def _emit_progress(self, done: int, total: int, waiting: list) -> None:
        w = self._worker
        if w is not None:
            w.progress.emit(done, total, waiting)

    def _on_progress(self, done: int, total: int, waiting: list) -> None:
        if not self._loading:
            return
        self.progress_bar.setRange(0, max(1, total))
        self.progress_bar.setValue(done)
        self.count_label.setText(tr("search.progress").format(done=done, total=total, n=len(waiting)))

    def _on_partial(self, partial: list) -> None:
        """Resultats partiels NDJSON : la table se re-affiche au fur et a mesure."""
        if not self._loading:
            return
        from ..daemon.client import dedup_streams

        self.results = dedup_streams(list(self.results) + list(partial))
        self._render()

    def _set_loading(self, loading: bool, message: str = "") -> None:
        self._loading = loading
        self.empty_label.setText(message)
        self.empty_box.setVisible(loading or not self.results)
        self.results_stack.setVisible(not loading and bool(self.results))
        self.count_label.setText(message if loading else tr("search.count").format(n=len(self.results)))
        self.search_input.setEnabled(not loading)
        self.cancel_btn.setVisible(loading)
        self.progress_bar.setVisible(loading)
        if loading:
            # TMDB : pas d'evenements de progression -> barre indeterminee (busy)
            self.progress_bar.setRange(0, 0 if not self.raw_mode else 100)

    def _release_worker(self) -> None:
        """Lache la reference du worker en attendant la fin reelle du thread
        (sinon le GC detruit le QThread en cours -> abort du process)."""
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.wait(2000)

    def stop(self) -> None:
        """Arrete le worker en cours (fermeture fenetre / destruction du widget)."""
        worker, self._worker = self._worker, None
        if worker is not None and worker.isRunning():
            worker.cancelled = True
            worker.wait(2000)

    def _on_search_done(self, results: list) -> None:
        from ..daemon.client import dedup_streams

        self._release_worker()
        local_uris = {r.uri for r in self._local_results}
        remote = [r for r in dedup_streams(list(results)) if r.uri not in local_uris]
        self.results = list(self._local_results) + remote
        self._set_loading(False)
        self._render()

    def _on_search_failed(self, message: str) -> None:
        self._release_worker()
        self.results = []
        self._set_loading(False)
        self.empty_label.setText(tr("catalog.error").format(exc=message))
        self.empty_box.setVisible(True)
        self.results_stack.setVisible(False)
        self.count_label.setText("")

    # --- tri + pagination (mode Providers) -----------------------------------

    def _on_sort_header(self, col: int) -> None:
        if not self.raw_mode:
            return
        if self._sort_col == col:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = col
            _, self._sort_desc = RAW_SORT_KEYS[col]
        self.page = 0
        self._render()

    def _sorted(self) -> list[TorrentResult]:
        items = list(self.results)
        if self._sort_col in RAW_SORT_KEYS:
            key = RAW_SORT_KEYS[self._sort_col][0]
            items.sort(key=lambda r: (getattr(r, key) or "").lower() if isinstance(getattr(r, key), str) else (getattr(r, key) or 0), reverse=self._sort_desc)
        return items

    def _prev_page(self) -> None:
        if self.page > 0:
            self.page -= 1
            self._render()

    def _next_page(self) -> None:
        self.page += 1
        self._render()

    # --- rendu ---------------------------------------------------------------

    def _render(self) -> None:
        has = bool(self.results)
        self.results_stack.setVisible(has and not self._loading)
        self.empty_box.setVisible(not has or self._loading)
        if not has:
            self.empty_label.setText(tr("search.empty_results"))
        self.count_label.setText(tr("search.count").format(n=len(self.results)))
        self.pager_widget.setVisible(self.raw_mode and has)
        if self.raw_mode:
            self.results_stack.setCurrentWidget(self.table)
            self._render_table()
        else:
            self.results_stack.setCurrentWidget(self.grid)
            self._render_grid()

    def _render_grid(self) -> None:
        self.grid.clear()
        self._thumb_items.clear()
        for r in self.results:
            item = QListWidgetItem()
            item.setSizeHint(CARD_SIZE + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip(r.title)
            self.grid.addItem(item)
            self._thumb_items[r.title] = item
            year = r.extra.get("year") if isinstance(r.extra, dict) else None
            if isinstance(r.extra, dict) and r.extra.get("local"):
                chip = tr("search.local.chip")
            elif year:
                chip = str(year)
            else:
                chip = r.media_type or ""
            item.setIcon(compose_card(placeholder_pixmap(r.title), r.title, chip))
            url = r.extra.get("poster") or r.extra.get("image") or r.extra.get("backdrop") if isinstance(r.extra, dict) else None
            self.loader.request(r.title, url, r.title)

    def _render_table(self) -> None:
        items = self._sorted()
        pages = max(1, (len(items) + RAW_PAGE_SIZE - 1) // RAW_PAGE_SIZE)
        self.page = min(self.page, pages - 1)
        self.table.setRowCount(0)
        for r in items[self.page * RAW_PAGE_SIZE : (self.page + 1) * RAW_PAGE_SIZE]:
            row = self.table.rowCount()
            self.table.insertRow(row)
            title = QTableWidgetItem(r.title)
            title.setData(Qt.ItemDataRole.UserRole, r)
            self.table.setItem(row, 0, title)
            self.table.setItem(row, 1, QTableWidgetItem(r.quality or "-"))
            size_item = QTableWidgetItem(format_size(r.size) if r.size else "-")
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 2, size_item)
            seeds = QTableWidgetItem(str(r.seeders))
            seeds.setData(Qt.ItemDataRole.UserRole, r.seeders)
            seeds.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 3, seeds)
            self.table.setItem(row, 4, QTableWidgetItem(r.source or "-"))
        self.page_label.setText(tr("pager.page").format(cur=self.page + 1, total=pages))
        self.prev_btn.setEnabled(self.page > 0)
        self.next_btn.setEnabled(self.page < pages - 1)
        self.table.horizontalHeader().setSortIndicator(self._sort_col if self._sort_col >= 0 else -1,
                                                        Qt.SortOrder.DescendingOrder if self._sort_desc else Qt.SortOrder.AscendingOrder)

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        item = self._thumb_items.get(key)
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(result, TorrentResult):
            year = result.extra.get("year") if isinstance(result.extra, dict) else None
            chip = str(year) if year else (result.media_type or "")
            item.setIcon(compose_card(pix, result.title, chip))

    def enqueue_row(self, row: int) -> None:
        """Emet enqueue_requested pour le torrent de la ligne `row` (testable sans menu)."""
        item = self.table.item(row, 0)
        result = item.data(Qt.ItemDataRole.UserRole) if item else None
        if isinstance(result, TorrentResult):
            self.enqueue_requested.emit(result)

    def _on_raw_context_menu(self, pos) -> None:
        item = self.table.itemAt(pos)
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(result, TorrentResult):
            return
        menu = QMenu(self)
        act_play = menu.addAction(tr("ctx.play_now"))
        act_queue = menu.addAction(tr("ctx.add_to_queue"))
        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is act_play:
            self.play_requested.emit(result)
        elif chosen is act_queue:
            self.enqueue_requested.emit(result)

    def _on_open(self) -> None:
        if self.raw_mode:
            item = self.table.item(self.table.currentRow(), 0)
            result = item.data(Qt.ItemDataRole.UserRole) if item else None
            if isinstance(result, TorrentResult):
                self.play_requested.emit(result)  # torrent direct : lecture immediate
            return
        item = self.grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(result, TorrentResult):
            return
        if isinstance(result.extra, dict) and result.extra.get("local") and result.uri:
            self.play_requested.emit(result)  # entree bibliothèque : lecture directe
            return
        self.open_media.emit(result)  # la page detail appartient a MainWindow
