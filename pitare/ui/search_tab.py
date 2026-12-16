"""Onglet Recherche unifiée : une requête lance en parallèle TMDB (films/séries),
AniList (anime), les providers de torrents (recherche brute NDJSON progressive)
et la bibliothèque locale. La page résultats est une liste de sections
(Ma bibliothèque / Films & séries / Anime / Torrents) : chaque section
n'apparait que si elle a des résultats.

- carte média/anime -> page detail plein ecran (signal open_media, gérée par MainWindow)
- carte locale ou torrent brut -> lecture directe (play_requested)

Les recherches tournent dans des QThread (les providers mettent ~30 s,
l'UI ne doit pas geler) ; les torrents s'affichent au fur et à mesure.
"""


from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..anime import TmdbResolver, anime_to_result, search_anime
from ..config import default_config_dir, load_settings
from ..daemon.client import DaemonError, ElementumClient, TorrentResult, dedup_streams, rank_torrents
from ..i18n import tr
from ..media import format_size
from .card_grid import CardGrid, CardItem
from .filter_chips import FilterChips, filter_pair
from .flow_layout import FlowLayout
from .rows import RecommendedRowDelegate, _RECOMMENDED_ROLE, quality_tier, seeders_health, seeders_per_go
from .section import CollapsibleSection
from .thumbnails import CARD_SIZE, ThumbnailLoader, card_flags, card_meta, compose_card, placeholder_pixmap, year_of

RAW_HEADER_KEYS = ["raw.col.title", "raw.col.quality", "raw.col.size", "raw.col.seeds", "raw.col.source"]
RAW_PAGE_SIZE = 50
RAW_MAX_ROWS = 14  # hauteur max de la table torrents dans la section scrollable
ANIME_PAGE_SIZE = 8  # nb de résultats AniList demandés par recherche unifiée
SEARCH_LIMIT = 20  # nb de résultats TMDB par type (movie/show) et par page dans la recherche unifiée
# colonnes triables : index -> (champ, desc par defaut)
RAW_SORT_KEYS = {0: ("title", False), 1: ("quality", False), 2: ("size", True), 3: ("seeders", True), 4: ("source", False)}
# colonnes masquables de la grille torrents recherche (lot C) : index -> clé persistée
_RAW_COL_KEYS = {0: "title", 1: "quality", 2: "size", 3: "seeders", 4: "source", 5: "actions"}
_RAW_COL_LABELS = {0: "raw.col.title", 1: "raw.col.quality", 2: "raw.col.size", 3: "raw.col.seeds", 4: "raw.col.source", 5: "streams.col.actions"}


class _SearchWorker(QThread):
    """Recherche dans un thread : les providers mettent ~30 s, l'UI ne doit pas geler.

    Annulation cooperative : poser `cancelled` -> le resultat est ignore a la fin
    (jamais de terminate() : unsafe sur un thread bloque dans un appel HTTP).
    """

    done = Signal(list)  # list[TorrentResult], ou [items, total_pages] pour la source tmdb
    failed = Signal(str)
    progress = Signal(int, int, list)  # done, total, waiting (recherche brute NDJSON)
    partial = Signal(list)  # resultats partiels NDJSON (un event "streams" par provider)

    def __init__(self, fn) -> None:
        super().__init__()
        self._fn = fn
        self.cancelled = False
        # keepalive : garde la reference du wrapper jusqu'au 'finished' REEL du thread.
        # Sans ca, un pop de _workers entre done.emit() (dans run) et la fin de run()
        # detruit le QThread C++ encore running -> abort natif du process.
        self._keepalive = self
        self.finished.connect(self._drop_keepalive)

    def _drop_keepalive(self) -> None:
        self._keepalive = None

    def run(self) -> None:
        try:
            result = self._fn()
        except DaemonError as exc:
            if not self.cancelled:
                self.failed.emit(str(exc))
            return
        except Exception as exc:  # toute erreur -> failed (sinon l'UI reste bloquée sur "Recherche...")
            if not self.cancelled:
                self.failed.emit(str(exc))
            return
        if not self.cancelled:
            self.done.emit(result)


class SearchTab(QWidget):
    play_requested = Signal(object)  # TorrentResult (stream) emis par la liste brute / les entrees locales
    enqueue_requested = Signal(object)  # meme stream, pour la file d'attente
    open_media = Signal(object)  # TorrentResult (fiche media) -> page detail partagee de MainWindow

    def __init__(self, client: ElementumClient, library=None) -> None:
        super().__init__()
        self.client = client
        self.library = library  # Library pour la section "Reprendre la lecture" de l'accueil
        self._searched = False  # une recherche a ete lancee -> l'accueil est masque
        self._home_loaded = False
        self.results: list[TorrentResult] = []  # torrents bruts (section Torrents)
        self.tmdb_results: list[TorrentResult] = []  # films & séries TMDB
        self._tmdb_page = 1  # dernière page TMDB chargée (movie + show)
        self._tmdb_has_more = False  # le daemon a encore des pages (total_pages > page)
        self.anime_results: list[TorrentResult] = []  # anime AniList
        self._local_results: list[TorrentResult] = []  # entrees bibliothèque (recherche globale)
        self._workers: dict[str, _SearchWorker] = {}  # source -> worker en cours
        self._search_gen = 0  # generation de recherche : un worker tmdb_more d'une recherche anterieure ne doit plus rien modifier
        self._graveyard: list = []  # workers annules : on garde la reference jusqu'a leur fin reelle
        self._last_open: dict[str, float] = {}  # debounce des ouvertures (double-clic = 2 signaux)
        self._card_grids: list[tuple] = []  # (grid, thumb_map, chip_fn) — cards avec hover overlay+meta
        self._collapsed: dict[str, bool] = {}  # cle de section -> repliee
        self._grid_mode: dict[str, bool] = {}  # cle de section catalogue -> grille complete (sinon carrousel)
        self._resume_entry: dict | None = None  # entrée affichée dans le hero « Reprendre »
        self.destroyed.connect(self.stop)  # jamais de QThread detruit en vol (abort du process)
        self._loading = False
        self._search_active = False  # une recherche est en cours (vs workers home)
        self.page = 0
        self._sort_col = -1
        self._sort_desc = False
        self._excluded_sources = set()  # sources exclues via menu contextuel (lot B)
        self.resolver = TmdbResolver(client, default_config_dir() / "anime" / "tmdb_cache.json")
        self._theme = "dark"  # propagated via set_theme (F12: card/placeholder contrast)
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs", theme=self._theme)
        self.destroyed.connect(self.loader.stop)  # stoppe aussi les fetchs de vignettes en vol
        self.loader.loaded.connect(self._on_thumbnail)
        # cle vignette -> item de grille, par section (O(1))
        self._local_thumb_items: dict[str, object] = {}
        self._thumb_items: dict[str, object] = {}
        self._anime_thumb_items: dict[str, object] = {}
        self._home_thumb_items: dict[str, object] = {}

        from . import icons as ui_icons
        from .empty_state import ICON_COLOR, make_empty_box

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        # A1 : un seul champ de recherche (la barre globale de la fenetre) —
        # pas de doublon ici. La requete courante est portee par current_query.
        self.current_query = ""
        bar.addStretch(1)
        self.cancel_btn = QPushButton(tr("search.cancel"))
        self.cancel_btn.setObjectName("secondary")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._on_cancel)
        bar.addWidget(self.cancel_btn)
        self.count_label = QLabel("")
        self.count_label.setObjectName("subtitle")
        bar.addWidget(self.count_label)
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("searchProgress")
        self.progress_bar.setFixedWidth(220)
        self.progress_bar.setVisible(False)
        bar.addWidget(self.progress_bar)
        layout.addLayout(bar)

        # --- sections de résultats (scrollable) ------------------------------
        self.scroll = QScrollArea()
        self.scroll.setObjectName("searchScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sections = QWidget()
        self.sections_layout = QVBoxLayout(self.sections)
        self.sections_layout.setContentsMargins(0, 0, 0, 0)
        self.sections_layout.setSpacing(24)
        self.scroll.setWidget(self.sections)
        layout.addWidget(self.scroll, 1)

        # skeletons shimmer pendant le chargement (quand aucune section n'a encore de résultats)
        from .skeleton import skeleton_row

        self.skeletons = skeleton_row(8)
        self.skeletons.setVisible(False)
        layout.addWidget(self.skeletons)

        def _make_grid():
            grid = CardGrid()
            grid.setObjectName("cardGrid")
            # carrousel par défaut : une ligne horizontale scrollable (voir _apply_grid_flow)
            grid.set_grid_mode(False)
            return grid

        def _make_section(title_key: str, key: str, allow_grid: bool = False, container=None):
            sec = CollapsibleSection(tr(title_key), allow_grid=allow_grid)
            (container or self.sections_layout).addWidget(sec)
            sec.collapsed_changed.connect(lambda c, k=key: self._on_section_toggled(k, not c))
            if allow_grid:
                sec.header.grid_toggled.connect(lambda g, k=key: self._on_grid_toggled(k, g))
            return sec, sec.header.title_label, sec.body_layout

        self.sec_local, self.sec_local_header, local_v = _make_section("search.section.local", "local", allow_grid=True)
        self.local_grid = _make_grid()
        self.local_grid.clicked.connect(self._on_open_local)  # simple clic, comme Catalogue/Anime
        self.local_grid.itemActivated.connect(self._on_open_local)  # Entrée clavier
        local_v.addWidget(self.local_grid)
        self._register_card_grid(self.local_grid, self._local_thumb_items, lambda r: tr("search.local.chip"))

        self.sec_media, self.sec_media_header, media_v = _make_section("search.section.media", "media", allow_grid=True)

        # filtres client-side de la section Films & séries (aucune nouvelle recherche :
        # un changement de filtre ne fait que re-rendre la grille, voir _on_media_filter_changed)
        # FlowLayout de PAIRES label+contrôle indivisibles : au wrap, jamais de label orphelin
        media_filters = FlowLayout()
        media_filters.setSpacing(8)
        self.media_type_filter = QComboBox()
        self.media_type_filter.addItem(tr("search.filter.type.all"), None)
        self.media_type_filter.addItem(tr("search.filter.type.movies"), "movie")
        self.media_type_filter.addItem(tr("search.filter.type.shows"), "show")
        media_filters.addWidget(filter_pair(tr("filter.type") + " :", self.media_type_filter))

        self.media_rating_filter = QComboBox()
        self.media_rating_filter.addItem(tr("filter.rating.all"), None)
        for note in (6.0, 7.0, 8.0, 9.0):
            self.media_rating_filter.addItem(f"≥ {note:g}", note)
        media_filters.addWidget(filter_pair(tr("filter.rating") + " :", self.media_rating_filter))

        self.media_year_filter = QSpinBox()
        self.media_year_filter.setRange(1870, 2100)  # bornes validées côté serveur (catalog.go)
        self.media_year_filter.setSpecialValueText(tr("filter.year.all"))  # value == minimum -> « Toutes »
        self.media_year_filter.setMaximumWidth(110)
        media_filters.addWidget(filter_pair(tr("filter.year") + " :", self.media_year_filter))

        self.media_genre_filter = QComboBox()
        self.media_genre_filter.addItem(tr("filter.genre.all"), None)  # peuplée depuis /api/{kind}/genres
        media_filters.addWidget(filter_pair(tr("filter.genre") + " :", self.media_genre_filter))

        media_filters.addStretch(1)
        # connect après le peuplement initial : pas de signal parasite pendant le __init__
        self.media_type_filter.currentIndexChanged.connect(self._on_media_filter_changed)
        self.media_rating_filter.currentIndexChanged.connect(self._on_media_filter_changed)
        self.media_year_filter.valueChanged.connect(self._on_media_filter_changed)
        self.media_genre_filter.currentIndexChanged.connect(self._on_media_filter_changed)
        media_v.insertLayout(0, media_filters)  # au-dessus de la grille
        # chips des filtres actifs de la section média (recalculés à chaque _render)
        self.media_chips = FilterChips()
        media_v.insertWidget(1, self.media_chips)

        self.grid = _make_grid()
        self.grid.clicked.connect(self._on_open_media)  # simple clic = ouvrir la fiche
        self.grid.itemActivated.connect(self._on_open_media)  # Entrée clavier
        media_v.addWidget(self.grid)
        self._register_card_grid(self.grid, self._thumb_items, self._media_chip)

        # « Voir plus » : charge la page TMDB suivante (movie + show) quand total_pages > page
        self.media_more_btn = QPushButton(tr("search.media.more"))
        self.media_more_btn.setObjectName("secondary")
        self.media_more_btn.setVisible(False)
        self.media_more_btn.clicked.connect(self._on_media_voir_plus)
        media_v.addWidget(self.media_more_btn)

        self.sec_anime, self.sec_anime_header, anime_v = _make_section("search.section.anime", "anime", allow_grid=True)
        self.anime_grid = _make_grid()
        self.anime_grid.clicked.connect(self._on_open_anime)
        self.anime_grid.itemActivated.connect(self._on_open_anime)  # Entrée clavier
        anime_v.addWidget(self.anime_grid)
        self._register_card_grid(self.anime_grid, self._anime_thumb_items, self._anime_chip)

        self.sec_raw, self.sec_raw_header, raw_v = _make_section("search.section.torrents", "raw")
        self.raw_warning = QLabel(tr("search.raw.warning"))
        self.raw_warning.setObjectName("subtitle")
        self.raw_warning.setWordWrap(True)
        raw_v.addWidget(self.raw_warning)

        # filtres client-side de la section Torrents (qualite, seeders min, source, taille min, exclusions)
        # FlowLayout de paires indivisibles (comme la section média) : wrappe sans casser label/contrôle
        raw_filters = FlowLayout()
        self.quality_box = QComboBox()
        self.quality_box.addItems([tr("filter.quality.all"), "720p", "1080p", "2160p", "4K"])
        self.quality_box.currentIndexChanged.connect(self._render)
        raw_filters.addWidget(filter_pair(tr("filter.quality") + " :", self.quality_box))
        self.seeders_box = QSpinBox()
        self.seeders_box.setRange(0, 99999)
        self.seeders_box.setSpecialValueText(tr("filter.quality.all"))
        self.seeders_box.valueChanged.connect(self._render)
        raw_filters.addWidget(filter_pair(tr("raw.filter.seeders") + " :", self.seeders_box))
        self.source_filter = QComboBox()
        self.source_filter.addItem(tr("raw.filter.all"), None)  # repeuplee a chaque rendu depuis les resultats
        self.source_filter.currentIndexChanged.connect(self._render)
        raw_filters.addWidget(filter_pair(tr("raw.filter.source") + " :", self.source_filter))
        raw_filters.addStretch(1)
        raw_v.addLayout(raw_filters)

        # 2e ligne de filtres (une seule ligne depasserait la largeur de la fenetre)
        raw_filters2 = FlowLayout()
        self.size_min_filter = QSpinBox()
        self.size_min_filter.setRange(0, 100000)
        self.size_min_filter.setSpecialValueText(tr("raw.filter.all"))  # 0 = toutes tailles
        self.size_min_filter.valueChanged.connect(self._render)
        raw_filters2.addWidget(filter_pair(tr("raw.filter.size") + " :", self.size_min_filter))
        self.excl_edit = QLineEdit()
        self.excl_edit.setPlaceholderText(tr("raw.filter.exclude.placeholder"))
        self.excl_edit.setClearButtonEnabled(True)
        self.excl_edit.setMinimumWidth(120)  # ne pas s'effondrer quand la barre est pleine
        self.excl_edit.setMaximumWidth(200)
        self._raw_filter_timer = QTimer(self)  # debounce 300 ms comme anime_tab._filter_timer
        self._raw_filter_timer.setSingleShot(True)
        self._raw_filter_timer.setInterval(300)
        self._raw_filter_timer.timeout.connect(self._render)
        self.excl_edit.textChanged.connect(lambda _=None: self._raw_filter_timer.start())
        self.incl_edit = QLineEdit()
        self.incl_edit.setPlaceholderText(tr("raw.filter.include.placeholder"))
        self.incl_edit.setClearButtonEnabled(True)
        self.incl_edit.setMinimumWidth(120)
        self.incl_edit.setMaximumWidth(200)
        self.incl_edit.textChanged.connect(lambda _=None: self._raw_filter_timer.start())
        raw_filters2.addWidget(filter_pair(tr("raw.filter.include") + " :", self.incl_edit))
        raw_filters2.addWidget(filter_pair(tr("raw.filter.exclude") + " :", self.excl_edit))
        raw_filters2.addStretch(1)
        raw_v.addLayout(raw_filters2)
        # chips des filtres actifs de la section torrents (recalculés à chaque _render)
        self.raw_chips = FilterChips()
        raw_v.addWidget(self.raw_chips)

        self.table = QTableWidget(0, len(RAW_HEADER_KEYS) + 1)  # + colonne actions (lot B)
        self.table.setObjectName("rawTable")
        self.table.setHorizontalHeaderLabels([tr(k) for k in RAW_HEADER_KEYS] + [""])  # en-tête actions vide (boutons avec tooltips)
        # F7 : chaque header aligne comme ses cellules (texte a gauche, chiffres a droite)
        for _col in range(len(RAW_HEADER_KEYS)):
            _hitem = self.table.horizontalHeaderItem(_col)
            if _hitem is not None:
                _hitem.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter if _col in (2, 3)  # Taille, Seeds
                    else Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                )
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
        for c in (2, 3, 4):
            header.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        # qualité (chip avec padding) et actions (2 boutons) en largeur fixe pour éviter le rognage
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 96)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(5, 64)
        self.table.setItemDelegate(RecommendedRowDelegate(self.table))
        self.table.viewport().installEventFilter(self)  # hover -> actions visibles
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._on_raw_header_menu)
        self._apply_raw_columns(load_settings().search_columns)
        # NB: cellActivated couvre double-clic ET Entrée ; ne PAS connecter aussi
        # doubleClicked (un double-clic émettrait les deux signaux -> lecture x2)
        self.table.cellActivated.connect(self._on_open_raw)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_raw_context_menu)
        raw_v.addWidget(self.table)

        # pagination (section Torrents)
        self.pager_widget = QWidget()
        pager = QHBoxLayout(self.pager_widget)
        pager.setContentsMargins(0, 0, 0, 0)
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
        raw_v.addWidget(self.pager_widget)

        self.sections_layout.addStretch(1)

        empty_box, self.empty_label, _hint = make_empty_box("search", tr("empty"), tr("search.empty.hint"))
        self.retry_btn = QPushButton(tr("panel.retry"))
        self.retry_btn.setObjectName("secondary")
        self.retry_btn.setVisible(False)
        self.retry_btn.clicked.connect(lambda: self._on_search(keep_local=True))
        empty_box.layout().addWidget(self.retry_btn)
        layout.addWidget(empty_box, 1)
        self.empty_box = empty_box
        self.empty_box.setVisible(False)  # affiche seulement après une recherche sans résultat
        self.scroll.setVisible(False)

        # écran d'accueil affiché tant qu'aucune recherche n'a été lancée
        self.home = self._build_home()
        layout.addWidget(self.home, 1)

        for sec in (self.sec_local, self.sec_media, self.sec_anime, self.sec_raw):
            sec.setVisible(False)

        # genres TMDB localisés (movies + shows fusionnés, dedup par id) pour le filtre Genre
        self._load_media_genres()

    def run_search(self, query: str, local: list | None = None) -> None:
        """Lance une recherche depuis la barre globale de la fenetre principale.

        `local` : entrees de la bibliothèque (historique/favoris) dont le titre
        matche la requete — affichees dans la section "Ma bibliothèque".
        """
        self._local_results = list(local or [])
        self.current_query = query
        self._searched = True
        self.home.setVisible(False)
        self._on_search(keep_local=True)

    # --- lancement parallèle des sources ------------------------------------

    def _on_search(self, keep_local: bool = False) -> None:
        query = self.current_query.strip()
        if not query:
            return
        if not keep_local:
            # recherche tapee dans l'onglet : les entrees locales d'une recherche
            # globale precedente ne correspondent plus a cette requete
            self._local_results = []
        self._cancel_workers()  # une nouvelle recherche remplace TOUS les workers en cours (y compris tmdb_more, qui tourne hors _loading)
        self._search_gen += 1  # invalide les workers « Voir plus » d'une recherche precedente
        self._load_media_genres()  # re-armé si le cancel ci-dessus a annulé le worker genres (no-op si déjà chargés)
        self.page = 0
        self._sort_col = -1
        self._sort_desc = False
        self.results = []
        self._raw_query = ""
        self.tmdb_results = []
        self._tmdb_page = 1
        self._tmdb_has_more = False
        self.anime_results = []
        self.retry_btn.setVisible(False)
        self._search_active = True
        self._set_loading(True, tr("search.running"))
        self._render()
        self._spawn("tmdb", _SearchWorker(lambda: self._fetch_tmdb(query, 1)), self._on_tmdb_done)
        self._spawn("anime", _SearchWorker(lambda: self._fetch_anime(query)), self._on_anime_done)
        self._spawn_raw(query)

    def _spawn(self, key: str, worker: _SearchWorker, done_handler) -> None:
        worker.done.connect(lambda res, k=key, h=done_handler: self._on_done(k, h, res))
        worker.failed.connect(lambda msg, k=key: self._on_failed(k, msg))
        self._workers[key] = worker
        worker.start()

    def _spawn_raw(self, query: str) -> None:
        worker = None

        self._raw_query = query  # pour le tri de pertinence à la fin (rank_torrents)

        def fn():
            return self.client.search_torrents(
                query,
                # closure sur le worker lui-meme : pas de lecture de self._workers depuis le thread
                progress_cb=lambda d, t, waiting: worker.progress.emit(d, t, waiting),
                streams_cb=lambda s: worker.partial.emit(s),
            )

        worker = _SearchWorker(fn)
        worker.progress.connect(self._on_progress)
        worker.partial.connect(self._on_partial)
        self._spawn("raw", worker, self._on_raw_done)

    def _fetch_anime(self, query: str) -> list:
        """Recherche AniList + resolution TMDB (cache disque) dans le worker."""
        entries = search_anime(query, per_page=ANIME_PAGE_SIZE)
        out = []
        for e in entries:
            try:
                tmdb_id = self.resolver.resolve(e)
            except Exception:
                tmdb_id = 0
            out.append(anime_to_result(e, tmdb_id))
        return out

    def _on_done(self, key: str, handler, results: list) -> None:
        from .workers import cancel_worker

        worker = self._workers.pop(key, None)
        cancel_worker(worker, self._graveyard)  # lache la reference apres la fin reelle du thread
        handler(results)
        # éteint le chargement seulement à la fin d'une recherche en cours (pas les workers home)
        if not self._workers and self._search_active:
            self._search_active = False
            self._set_loading(False)
            self._render()  # met à jour le résumé (count_label) une fois le chargement terminé

    def _on_failed(self, key: str, message: str) -> None:
        from .workers import cancel_worker

        worker = self._workers.pop(key, None)
        cancel_worker(worker, self._graveyard)  # ref gardée jusqu'à la fin réelle du thread
        # une source en échec ne vide pas les autres ; on garde les partiels reçus
        if not self._workers:
            self._set_loading(False)
            if not self._any_results():
                self.empty_label.setText(tr("catalog.error").format(exc=message))
                self.retry_btn.setVisible(True)  # toutes les sources ont echoue : proposer de reessayer
            else:
                self.retry_btn.setVisible(False)
        self._render()

    # --- source TMDB (films & séries) : search_page paginee + « Voir plus » -----

    def _fetch_tmdb(self, query: str, page: int):
        """Une page de la recherche TMDB : movie ET show via search_page (un appel par type,
        le daemon ne prend qu'un type à la fois). Retourne (items, total_pages max)."""
        search_page = getattr(self.client, "search_page", None)
        if search_page is None:  # client minimal (tests) : repli sur search() sans meta
            return [self.client.search(query), 1]
        pages = [search_page(query, t, page=page, limit=SEARCH_LIMIT) for t in ("movie", "show")]
        items = [r for p in pages for r in p.items]
        total_pages = max((p.total_pages for p in pages), default=1)
        return [items, total_pages]  # payload list (signal done = Signal(list))

    @staticmethod
    def _tmdb_key(r: TorrentResult):
        tmdb_id = r.extra.get("tmdb_id") if isinstance(r.extra, dict) else None
        return (r.media_type, tmdb_id if tmdb_id else r.title)  # repli sur le titre si pas de tmdb_id

    def _dedup_tmdb(self, results: list, base: list | None = None) -> list:
        """Dedup par (type, tmdb_id) au-dessus de `base` (résultats déjà chargés)."""
        local_uris = {r.uri for r in self._local_results}
        seen = {self._tmdb_key(r) for r in (base or [])}
        out = list(base or [])
        for r in results:
            if r.uri in local_uris:
                continue
            key = self._tmdb_key(r)
            if key in seen:
                continue
            seen.add(key)
            out.append(r)
        return out

    @staticmethod
    def _tmdb_payload(payload):
        """(items, total_pages) depuis le payload du worker : [items, total_pages] ou liste nue."""
        if (isinstance(payload, list) and len(payload) == 2
                and isinstance(payload[0], list) and isinstance(payload[1], int)):
            return payload[0], payload[1]
        return payload, 1

    def _on_tmdb_done(self, payload) -> None:
        # payload = [items, total_pages] ; search_page interroge movie ET show : dedup par (type, tmdb_id)
        results, total_pages = self._tmdb_payload(payload)
        self.tmdb_results = self._dedup_tmdb(results)
        self._tmdb_page = 1
        self._tmdb_has_more = total_pages > 1
        self._render()

    def _on_media_voir_plus(self) -> None:
        """« Voir plus » : charge la page TMDB suivante (movie + show) et l'ajoute aux résultats."""
        w = self._workers.get("tmdb_more")
        if w is not None and w.isRunning():
            return  # chargement déjà en cours
        if self._loading or not self._tmdb_has_more:
            return
        query = self.current_query.strip()
        if not query:
            return
        next_page = self._tmdb_page + 1
        gen = self._search_gen
        self._spawn("tmdb_more", _SearchWorker(lambda: self._fetch_tmdb(query, next_page)),
                    lambda res, g=gen: self._on_tmdb_more_done(res, g))

    def _on_tmdb_more_done(self, payload, gen: int | None = None) -> None:
        if gen is not None and gen != self._search_gen:
            return  # worker « Voir plus » d'une recherche precedente : resultat ignore
        results, total_pages = self._tmdb_payload(payload)
        if total_pages <= self._tmdb_page:  # repli : liste nue (pas de meta)
            total_pages = self._tmdb_page + 1
        self.tmdb_results = self._dedup_tmdb(results, base=self.tmdb_results)
        self._tmdb_page += 1
        self._tmdb_has_more = total_pages > self._tmdb_page
        self._render()

    # --- filtres client-side de la section Films & séries ----------------------

    def _load_media_genres(self) -> None:
        """Genres TMDB localisés (movies + shows fusionnés, dedup par id) pour le filtre Genre."""
        genres_fn = getattr(self.client, "genres", None)
        if genres_fn is None:
            return
        if self.media_genre_filter.count() > 1:
            return  # genres déjà chargés (combo peuplée au-delà de « Tous »)
        w = self._workers.get("genres")
        if w is not None and w.isRunning():
            return  # chargement déjà en cours

        def fn() -> list:
            merged: dict[int, dict] = {}
            for kind in ("movies", "shows"):
                try:
                    for g in genres_fn(kind) or []:
                        if isinstance(g, dict) and g.get("id") is not None:
                            merged.setdefault(int(g["id"]), g)
                except Exception:
                    pass  # un kind indisponible ne bloque pas l'autre
            return [merged[k] for k in sorted(merged)]

        self._spawn("genres", _SearchWorker(fn), self._on_genres_done)

    def _on_genres_done(self, genres: list) -> None:
        if not genres:
            return
        current = self.media_genre_filter.currentData()
        self.media_genre_filter.blockSignals(True)
        self.media_genre_filter.clear()
        self.media_genre_filter.addItem(tr("filter.genre.all"), None)
        for g in genres:
            self.media_genre_filter.addItem(str(g.get("name") or g.get("id")), int(g.get("id")))
        idx = self.media_genre_filter.findData(current)
        self.media_genre_filter.setCurrentIndex(idx if idx >= 0 else 0)  # restaure la sélection
        self.media_genre_filter.blockSignals(False)

    def _on_media_filter_changed(self, *args) -> None:
        """Un filtre change -> re-rendu uniquement (filtrage client-side, JAMAIS de nouvelle recherche)."""
        self._render()

    def _update_media_chips(self) -> None:
        """Chips des filtres actifs de la section média (type/note/année/genre) :
        purs filtres client-side, le reset remet le widget à défaut et le signal
        connecté appelle _render() directement (pas de nouvelle recherche)."""
        chips = []
        if self.media_type_filter.currentData() is not None:
            chips.append(("type", f"{tr('filter.type')} : {self.media_type_filter.currentText()}",
                          lambda: self.media_type_filter.setCurrentIndex(0)))
        if self.media_rating_filter.currentData() is not None:
            chips.append(("rating", f"{tr('filter.rating')} : {self.media_rating_filter.currentText()}",
                          lambda: self.media_rating_filter.setCurrentIndex(0)))
        year = self.media_year_filter.value()
        if year != self.media_year_filter.minimum():
            chips.append(("year", f"{tr('filter.year')} : {year}",
                          lambda: self.media_year_filter.setValue(self.media_year_filter.minimum())))
        if self.media_genre_filter.currentData() is not None:
            chips.append(("genre", f"{tr('filter.genre')} : {self.media_genre_filter.currentText()}",
                          lambda: self.media_genre_filter.setCurrentIndex(0)))
        self.media_chips.set_chips(chips)

    def _reset_excl(self) -> None:
        """Vide le champ d'exclusions (sans attendre le debounce) puis re-rend.

        setText AVANT le stop() : textChanged re-arme le timer de debounce,
        le stop() juste apres l'annule -> un seul _render(), pas de 2e render parasite.
        """
        self.excl_edit.setText("")
        self._raw_filter_timer.stop()
        self._render()

    def _update_raw_chips(self) -> None:
        """Chips des filtres actifs de la section torrents (qualité/seeders/source/
        taille/exclusions) : purs filtres client-side, reset -> _render() direct."""
        chips = []
        q = self.quality_box.currentText()
        if q and q != tr("filter.quality.all"):
            chips.append(("quality", f"{tr('filter.quality')} : {q}",
                          lambda: self.quality_box.setCurrentIndex(0)))
        seeds = self.seeders_box.value()
        if seeds:
            chips.append(("seeders", f"{tr('raw.filter.seeders')} : ≥ {seeds}",
                          lambda: self.seeders_box.setValue(0)))
        src = self.source_filter.currentData()
        if src is not None:
            chips.append(("source", f"{tr('raw.filter.source')} : {src}",
                          lambda: self.source_filter.setCurrentIndex(0)))
        size = self.size_min_filter.value()
        if size:
            chips.append(("size", f"{tr('raw.filter.size')} : ≥ {size}",
                          lambda: self.size_min_filter.setValue(0)))
        excl = self.excl_edit.text().strip()
        if excl:
            chips.append(("exclude", f"{tr('raw.filter.exclude')} : {excl}", self._reset_excl))
        self.raw_chips.set_chips(chips)

    @staticmethod
    def _rating_of(r: TorrentResult) -> float:
        extra = r.extra if isinstance(r.extra, dict) else {}
        for k in ("rating", "vote_average"):
            v = extra.get(k)
            if v is None:
                continue
            try:
                return float(v)
            except (TypeError, ValueError):
                continue
        return 0.0

    @staticmethod
    def _year_of(r: TorrentResult) -> str:
        """Année affichable d'un résultat — déléguée au helper partagé thumbnails.year_of."""
        return year_of(r)

    def _filtered_tmdb(self) -> list[TorrentResult]:
        """Filtres client-side (type/note/année/genre) appliqués à self.tmdb_results."""
        items = list(self.tmdb_results)

        type_data = self.media_type_filter.currentData()
        if type_data:
            items = [r for r in items if (r.media_type or "") == type_data]

        rating_min = self.media_rating_filter.currentData()
        if rating_min is not None:
            items = [r for r in items if self._rating_of(r) >= float(rating_min)]

        year_val = self.media_year_filter.value()
        if year_val != self.media_year_filter.minimum():  # minimum = « Toutes » (specialValueText)
            items = [r for r in items if self._year_of(r) == str(year_val)]

        genre_id = self.media_genre_filter.currentData()
        if genre_id is not None:
            gid = int(genre_id)
            gname = self.media_genre_filter.currentText()

            def _gmatch(r) -> bool:
                extra = r.extra if isinstance(r.extra, dict) else {}
                try:
                    if gid in [int(x) for x in (extra.get("genre_ids") or [])]:
                        return True
                except (TypeError, ValueError):
                    pass
                for g in extra.get("genres") or []:
                    if isinstance(g, dict):
                        try:
                            if int(g.get("id") or -1) == gid:
                                return True
                        except (TypeError, ValueError):
                            pass
                        if str(g.get("name") or "") == gname:
                            return True
                    elif str(g) == gname:
                        return True
                return False

            items = [r for r in items if _gmatch(r)]

        return items

    def _on_anime_done(self, results: list) -> None:
        self.anime_results = list(results)
        self._render()

    def _on_raw_done(self, results: list) -> None:
        merged = dedup_streams(list(self.results) + list(results))
        # tri de pertinence à la requête (les partiels NDJSON arrivent en streaming,
        # le classement final s'applique sur la liste fusionnée)
        self.results = rank_torrents(self._raw_query, merged)
        self._render()

    def _cancel_workers(self) -> None:
        """Annule tous les workers en cours. Ils restent references dans _graveyard
        jusqu'a leur fin reelle : jamais de QThread detruit en vol (abort du process)."""
        for key, w in list(self._workers.items()):
            if not w.isRunning():
                continue
            w.cancelled = True  # le resultat sera ignore quand le HTTP sera termine
            try:
                w.done.disconnect()
                w.failed.disconnect()
            except (TypeError, RuntimeError):
                pass
            if key == "raw":
                try:
                    w.progress.disconnect(self._on_progress)
                    w.partial.disconnect(self._on_partial)
                except (TypeError, RuntimeError):
                    pass
            self._graveyard.append(w)
            w.finished.connect(lambda w=w: self._drop_from_graveyard(w))
        self._workers.clear()

    def _drop_from_graveyard(self, w) -> None:
        try:
            if w in self._graveyard:
                self._graveyard.remove(w)
        except RuntimeError:
            pass  # widget detruit entre-temps : plus rien a faire

    def _on_cancel(self) -> None:
        """Annule toutes les recherches en cours (workers terminent proprement)."""
        self._cancel_workers()
        self._set_loading(False)
        self.empty_label.setText(tr("search.cancelled"))
        self.empty_box.setVisible(self._searched)
        self.home.setVisible(not self._searched)
        self.scroll.setVisible(False)
        self.count_label.setText("")

    def _on_progress(self, done: int, total: int, waiting: list) -> None:
        if not self._loading:
            return
        self.progress_bar.setRange(0, max(1, total))
        self.progress_bar.setValue(done)
        self.count_label.setText(tr("search.progress").format(done=done, total=total, n=len(waiting)))

    def _on_partial(self, partial: list) -> None:
        """Resultats partiels NDJSON : la section Torrents se peuple au fur et a mesure."""
        if not self._loading:
            return
        self.results = dedup_streams(list(self.results) + list(partial))
        self._render()

    def _set_loading(self, loading: bool, message: str = "") -> None:
        self._loading = loading
        self.empty_label.setText(message)
        has = self._any_results()
        self.empty_box.setVisible(not has and self._searched and not loading)
        self.home.setVisible(not self._searched)
        self.scroll.setVisible(has)
        self.skeletons.setVisible(loading and not has)  # shimmer pendant la recherche
        self.cancel_btn.setVisible(loading)
        self.progress_bar.setVisible(loading)
        if loading:
            # TMDB/AniList : pas d'evenements de progression -> barre indeterminee (busy)
            self.progress_bar.setRange(0, 0)
            self.count_label.setText(message)

    def stop(self) -> None:
        """Arrete les workers en cours (fermeture fenetre / destruction du widget).
        Ils passent dans _graveyard : la reference n'est lachee qu'a leur fin reelle
        (sinon Qt aborte avec 'QThread: Destroyed while thread is still running')."""
        self._cancel_workers()
        # on attend un peu mais on ne vide PAS le graveyard : les refs restent jusqu'au
        # 'finished' de chaque worker (sinon destruction en vol -> abort au teardown)
        for w in list(self._graveyard):
            w.wait(2000)

    def _any_results(self) -> bool:
        return bool(self._local_results or self.tmdb_results or self.anime_results or self.results)

    # --- écran d'accueil (aucune recherche lancée) ----------------------------

    HOME_CHIPS = [
        ("home.chip.movies2026", "home.query.movies2026"),
        ("home.chip.series_pop", "home.query.series_pop"),
        ("home.chip.anime_pop", "home.query.anime_pop"),
        ("home.chip.scifi", "home.query.scifi"),
        ("home.chip.action", "home.query.action"),
        ("home.chip.docs", "home.query.docs"),
    ]

    def _build_home(self) -> QWidget:
        """Accueil de l'onglet Recherche : suggestions, tendances, reprendre."""
        home = QWidget()
        home.setObjectName("home")
        outer = QVBoxLayout(home)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setObjectName("homeScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.home_scroll = scroll
        content = QWidget()
        v = QVBoxLayout(content)
        v.setContentsMargins(24, 24, 24, 24)
        v.setSpacing(16)

        hero = QLabel(tr("home.title"))
        hero.setObjectName("homeTitle")
        hint = QLabel(tr("home.hint"))
        hint.setObjectName("homeHint")
        hint.setWordWrap(True)
        v.addWidget(hero)
        v.addWidget(hint)

        # hero « Reprendre la lecture » pleine largeur (visible si une lecture est en cours)
        from .hero_banner import HeroBanner

        self.resume_hero = HeroBanner(height=260)
        self.resume_hero.setVisible(False)
        v.addWidget(self.resume_hero)
        self.resume_play_btn = QPushButton(tr("library.ctx.resume"))
        self.resume_play_btn.setObjectName("primary")
        self.resume_play_btn.clicked.connect(self._on_resume_hero_clicked)
        self.resume_hero.actions_row.addWidget(self.resume_play_btn)

        chips_label = QLabel(tr("home.chips"))
        chips_label.setObjectName("subtitle")
        v.addWidget(chips_label)
        chips_row = QHBoxLayout()
        chips_row.setSpacing(8)
        self._chip_buttons = []
        for key, qkey in self.HOME_CHIPS:
            b = QPushButton(tr(key))
            b.setObjectName("chipSoft")
            q = tr(qkey)
            b.clicked.connect(lambda _checked=False, q=q: self.run_search(q))
            chips_row.addWidget(b)
            self._chip_buttons.append(b)
        chips_row.addStretch(1)
        v.addLayout(chips_row)

        self.sec_trends = CollapsibleSection(tr("home.trending"), allow_grid=True)
        self.sec_trends.setVisible(False)
        self.sec_trends.collapsed_changed.connect(lambda c: self._on_section_toggled("home_trends", not c))
        self.sec_trends.header.grid_toggled.connect(lambda g: self._on_grid_toggled("home_trends", g))
        v.addWidget(self.sec_trends)
        self.trend_title = self.sec_trends.header.title_label  # compat (titre seul, pas de compteur)
        self.trend_grid = CardGrid()
        self.trend_grid.setObjectName("cardGrid")
        self.trend_grid.set_grid_mode(False)  # carrousel : une ligne horizontale
        self.trend_grid.clicked.connect(self._on_trend_clicked)
        self.trend_grid.itemActivated.connect(self._on_trend_clicked)  # Entrée clavier
        self.sec_trends.add_body(self.trend_grid)
        self._register_card_grid(self.trend_grid, self._home_thumb_items, self._media_chip)

        self.sec_resume = CollapsibleSection(tr("home.resume"))
        self.sec_resume.setVisible(False)
        self.sec_resume.collapsed_changed.connect(lambda c: self._on_section_toggled("home_resume", not c))
        v.addWidget(self.sec_resume)
        self.resume_title = self.sec_resume.header.title_label  # compat
        self.resume_list = QListWidget()
        self.resume_list.setObjectName("resumeList")
        self.resume_list.setFixedHeight(4 * 40 + 8)
        self.resume_list.clicked.connect(self._on_resume_clicked)
        self.resume_list.itemActivated.connect(self._on_resume_clicked)  # Entrée clavier
        self.sec_resume.add_body(self.resume_list)

        v.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        return home

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.ensure_home_loaded()

    def ensure_home_loaded(self) -> None:
        """Charge tendances + reprendre une seule fois (workers async existants)."""
        if self._home_loaded or self._searched:
            return
        self._home_loaded = True
        self._load_trends()
        self._load_resume()

    def _load_trends(self) -> None:
        def fn() -> list:
            out: list = []
            try:
                out += self.client.list("movies", "popular")[:6]
            except Exception:
                pass
            try:
                out += self.client.list("shows", "popular")[:6]
            except Exception:
                pass
            return out[:12]

        self._spawn("home_trends", _SearchWorker(fn), self._on_trends_done)

    def _on_trends_done(self, results: list) -> None:
        results = [r for r in results if isinstance(r, TorrentResult)]
        self.sec_trends.setVisible(bool(results))
        if not results:
            return
        self.sec_trends.set_collapsed(self._collapsed.get("home_trends", False))
        self.sec_trends.set_grid_mode(self._grid_mode.get("home_trends", False))
        self._apply_grid_flow("home_trends")
        self.trend_grid.clear()
        self._home_thumb_items.clear()
        for r in results:
            item = CardItem()
            item.setSizeHint(self.trend_grid.card_size() + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip(r.title)
            key = r.title
            n = 2
            while key in self._home_thumb_items:  # titres identiques : cle unique
                key = f"{r.title}#{n}"
                n += 1
            self._home_thumb_items[key] = item
            item.setData(Qt.ItemDataRole.UserRole + 1, key)
            self._card_icon(self.trend_grid, item)
            self.trend_grid.addItem(item)
            url = (
                r.extra.get("poster") or r.extra.get("image") or r.extra.get("backdrop")
                if isinstance(r.extra, dict)
                else None
            )
            if url:
                self.loader.request(key, url, r.title)
        self._adjust_heights()

    def _on_trend_clicked(self) -> None:
        if not self._claim_open("home_trends"):
            return
        item = self.trend_grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(result, TorrentResult):
            self.open_media.emit(result)  # la page detail appartient a MainWindow

    def _load_resume(self) -> None:
        if self.library is None:
            return
        # lectures en cours uniquement (0.02 < progress < 0.98) : jamais les terminées à 100 %
        entries = [(e["uri"], e) for e in self.library.resumable_entries()][:4]
        self._fill_resume_hero(entries[0][1] if entries else None)
        self.sec_resume.setVisible(bool(entries))
        if entries:
            self.sec_resume.set_collapsed(self._collapsed.get("home_resume", False))
        self.resume_list.clear()
        for uri, e in entries:
            pct = int(round(float(e.get("progress", 0) or 0) * 100))
            item = QListWidgetItem(tr("home.resume_item").format(title=e.get("title") or uri, pct=pct))
            item.setData(Qt.ItemDataRole.UserRole, (uri, e))
            self.resume_list.addItem(item)

    def _fill_resume_hero(self, entry: dict | None) -> None:
        """Hero 'Reprendre' en haut de la home : la lecture en cours la plus récente."""
        if entry is None:
            self.resume_hero.setVisible(False)
            self._resume_entry = None
            return
        self._resume_entry = entry
        self.resume_hero.setVisible(True)
        title = entry.get("title") or entry.get("uri", "")
        progress = float(entry.get("progress") or 0)
        self.resume_hero.title_label.setText(title)
        self.resume_hero.meta_label.setText("")
        self.resume_hero.set_progress(progress)  # F6 : barre fine + % (plus de texte brut « 42% »)
        self.resume_hero.overview_label.setText("")
        self.resume_hero.set_backdrop(None)
        url = entry.get("poster") or entry.get("backdrop")
        if url:
            self.loader.request(f"resume:{entry.get('uri', '')}", url, title)

    def _on_resume_hero_clicked(self) -> None:
        entry = getattr(self, "_resume_entry", None)
        if not entry:
            return
        uri = entry.get("uri", "")
        if uri:
            self.play_requested.emit(
                TorrentResult(
                    title=entry.get("title") or "",
                    uri=uri,
                    media_type="movie",
                    extra={"local": True, "progress": float(entry.get("progress") or 0)},
                )
            )

    def _on_resume_clicked(self) -> None:
        if not self._claim_open("home_resume"):
            return
        item = self.resume_list.currentItem()
        if item is None:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        uri, e = data
        self.play_requested.emit(
            TorrentResult(
                title=e.get("title") or "",
                uri=uri,
                media_type="movie",
                extra={"local": True, "progress": float(e.get("progress", 0) or 0)},
            )
        )

    # --- tri + pagination (section Torrents) ---------------------------------

    def _on_sort_header(self, col: int) -> None:
        if col not in RAW_SORT_KEYS:
            return  # colonne actions (5) non triable
        if self._sort_col == col:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = col
            _, self._sort_desc = RAW_SORT_KEYS[col]
        self.page = 0
        self._render()

    def _sorted(self) -> list[TorrentResult]:
        items = list(self.results)
        q = self.quality_box.currentText()
        if q and q != tr("filter.quality.all"):
            _q = q.lower()
            def _qmatch(r):
                _rq = (r.quality or "").lower()
                return _q in _rq or (_q == "4k" and ("2160" in _rq or "4k" in _rq)) or (_q == "2160p" and "4k" in _rq)
            items = [r for r in items if _qmatch(r)]
        min_seeds = self.seeders_box.value()
        if min_seeds:
            items = [r for r in items if (r.seeders or 0) >= min_seeds]
        src = self.source_filter.currentData()
        if src:
            items = [r for r in items if r.source == src]
        min_go = self.size_min_filter.value()
        if min_go:
            # 1024**3 (GiB) comme format_size() qui affiche « Go » : le filtre colle à l'unité affichée
            items = [r for r in items if (r.size or 0) >= min_go * 1024 ** 3]
        words = self.excl_edit.text().lower().split()
        if words:
            items = [r for r in items if not any(w in (r.title or "").lower() for w in words)]
        in_words = self.incl_edit.text().lower().split()
        if in_words:
            items = [r for r in items if all(w in (r.title or "").lower() for w in in_words)]
        if self._excluded_sources:
            items = [r for r in items if r.source not in self._excluded_sources]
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
        has = self._any_results()
        self.scroll.setVisible(has)
        self.skeletons.setVisible(self._loading and not has)  # shimmer pendant la recherche
        # l'empty state n'apparait qu'après une recherche terminée sans résultat (ni en chargement)
        self.empty_box.setVisible(not has and self._searched and not self._loading)
        if not has and not self._loading:
            self.empty_label.setText(tr("search.empty_results"))
        self._render_grid_section(
            "local", self.sec_local, self.local_grid, self._local_results,
            self._local_thumb_items, "search.section.local", lambda r: tr("search.local.chip"),
        )
        self._render_grid_section(
            "media", self.sec_media, self.grid, self._filtered_tmdb(),
            self._thumb_items, "search.section.media", self._media_chip,
        )
        # « Voir plus » visible s'il reste des pages TMDB (et hors chargement)
        self.media_more_btn.setVisible(self._searched and self._tmdb_has_more and not self._loading)
        self._render_grid_section(
            "anime", self.sec_anime, self.anime_grid, self.anime_results,
            self._anime_thumb_items, "search.section.anime", self._anime_chip,
        )
        self._render_raw()
        if not self._loading:
            parts = []
            if self._local_results:
                parts.append(tr("search.summary.local").format(n=len(self._local_results)))
            if self.tmdb_results:
                parts.append(tr("search.summary.media").format(n=len(self.tmdb_results)))
            if self.anime_results:
                parts.append(tr("search.summary.anime").format(n=len(self.anime_results)))
            if self.results:
                parts.append(tr("search.summary.torrents").format(n=len(self._sorted())))  # compte apres filtres
            self.count_label.setText(" · ".join(parts))
        self._update_media_chips()  # chips des filtres actifs, au même endroit que count_label
        self._update_raw_chips()
        self._adjust_heights()

    @staticmethod
    def _media_chip(r: TorrentResult) -> str:
        if SearchTab._year_of(r):
            return ""  # l'année a son propre badge (year=) en haut à droite
        return r.media_type or ""

    @staticmethod
    def _anime_chip(r: TorrentResult) -> str:
        if isinstance(r.extra, dict):
            return str(r.extra.get("format") or "")  # l’année passe par year=
        return ""

    def _register_card_grid(self, grid, thumb_map, chip_fn) -> None:
        """Enregistre une grille de cards : hover = overlay + meta (2026-12-13), avec
        backdrop à la place du poster si préchargé (R14)."""
        self._card_grids.append((grid, thumb_map, chip_fn))
        grid.set_card_icon_fn(lambda item, hover, g=grid: self._card_icon(g, item, hover))
        grid.card_size_changed.connect(lambda size, g=grid: self._refit_grid(g, size))  # cards dynamiques (2026-12-13)

    def _refit_grid(self, grid, size) -> None:
        """Cards dynamiques (2026-12-13) : nouvelle taille -> sizeHint + recomposition de chaque carte."""
        hint = size + QSize(4, 4)
        for i in range(grid.count()):
            item = grid.item(i)
            item.setSizeHint(hint)
            self._card_icon(grid, item, False)

    def _card_icon(self, grid, item, hover: bool = False) -> None:
        """Icône d'une card de recherche (repos ou hover) : au hover, backdrop si en
        cache (R14) + overlay remonté + ligne meta (card_meta) ; sinon poster + badges."""
        r = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(r, TorrentResult):
            return
        chip_fn = next((cf for g, _tm, cf in self._card_grids if g is grid), self._media_chip)
        key = item.data(Qt.ItemDataRole.UserRole + 1) or r.title
        pix = self.loader.get(key + ":bd") if hover else None  # backdrop préchargé (R14)
        pix = pix or self.loader.get(key) or placeholder_pixmap(r.title, theme=self._theme)
        item.setIcon(compose_card(pix, r.title, chip_fn(r), year=self._year_of(r) or None,
                                  theme=self._theme, hover=hover, meta=card_meta(r), **card_flags(r)))

    def _render_grid_section(self, key, sec, grid, items, thumb_map, title_key, chip_fn) -> None:
        sec.setVisible(bool(items))
        if not items:
            return
        sec.header.set_title(tr(title_key))  # le compteur global (count_label) suffit
        sec.set_collapsed(self._collapsed.get(key, False))
        sec.set_grid_mode(self._grid_mode.get(key, False))
        self._apply_grid_flow(key)
        grid.clear()
        thumb_map.clear()
        for r in items:
            item = CardItem()
            item.setSizeHint(grid.card_size() + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip(r.title)
            grid.addItem(item)
            key = r.title
            n = 2
            while key in thumb_map:  # deux titres identiques dans la section : cle unique
                key = f"{r.title}#{n}"
                n += 1
            thumb_map[key] = item
            item.setData(Qt.ItemDataRole.UserRole + 1, key)  # clé vignette pour _card_icon (hover)
            self._card_icon(grid, item)
            url = r.extra.get("poster") or r.extra.get("image") or r.extra.get("backdrop") if isinstance(r.extra, dict) else None
            if url:
                self.loader.request(key, url, r.title)
            bd = r.extra.get("backdrop") if isinstance(r.extra, dict) else None
            if bd and bd != url:
                self.loader.request(key + ":bd", bd, r.title)  # précharge le backdrop pour le hover (R14)

    def _repopulate_source_filter(self) -> None:
        """Combo source = « Toutes » (None) + sources distinctes des résultats, triées.
        La sélection courante est conservée si elle est toujours présente."""
        sources = sorted({r.source for r in self.results if r.source})
        current = self.source_filter.currentData()
        self.source_filter.blockSignals(True)
        self.source_filter.clear()
        self.source_filter.addItem(tr("raw.filter.all"), None)
        for s in sources:
            self.source_filter.addItem(s, s)
        idx = self.source_filter.findData(current) if current else 0
        self.source_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self.source_filter.blockSignals(False)

    def _render_raw(self) -> None:
        self._repopulate_source_filter()
        has = bool(self.results)
        self.sec_raw.setVisible(has)
        if not has:
            self.pager_widget.setVisible(False)
            return
        self.sec_raw_header.setText(tr("search.section.torrents"))
        self.sec_raw.set_collapsed(self._collapsed.get("raw", False))
        self._render_table()
        self.pager_widget.setVisible(True)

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
            self.table.setItem(row, 1, QTableWidgetItem(r.quality or "-"))  # item conservé pour le tri
            q_label = QLabel(r.quality or "-")
            q_label.setObjectName("chip")
            q_label.setFixedWidth(94)  # pilule pleine largeur (colonne fixe 96)
            q_label.setProperty("quality", quality_tier(r.quality))
            q_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setCellWidget(row, 1, q_label)
            size_item = QTableWidgetItem(format_size(r.size) if r.size else "-")
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 2, size_item)
            seeds = QTableWidgetItem(str(r.seeders))
            seeds.setData(Qt.ItemDataRole.UserRole, r.seeders)
            seeds.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 3, seeds)  # item conservé pour le tri
            from .tokens import tokens as _tk3
            from PySide6.QtGui import QColor as _QC2
            _state = seeders_health(r.seeders or 0)
            seeds.setForeground(_QC2(_tk3(self._theme)[{"ok": "ok", "warn": "warn", "low": "faint"}[_state]]))
            if _state == "ok":
                _f = seeds.font()
                _f.setBold(True)
                seeds.setFont(_f)
            ratio = seeders_per_go(r.size, r.seeders or 0)
            if ratio is not None:
                seeds.setToolTip(tr("streams.seeders_health_tooltip").format(ratio=ratio))
            self.table.setItem(row, 4, QTableWidgetItem(r.source or "-"))
            # actions inline (lot B)
            from . import icons as _icons
            from .tokens import tokens as _tk
            actions = QWidget()
            actions.setObjectName("rowActions")
            al = QHBoxLayout(actions)
            al.setContentsMargins(4, 0, 4, 0)
            al.setSpacing(2)
            play_btn = QToolButton()
            play_btn.setObjectName("rowAction")
            play_btn.setToolTip(tr("ctx.play_now"))
            play_btn.setIcon(_icons.icon("play", 14, _tk(self._theme)["muted"]))
            play_btn.setAutoRaise(True)
            play_btn.clicked.connect(lambda _c, rr=r: self.play_requested.emit(rr))
            queue_btn = QToolButton()
            queue_btn.setObjectName("rowAction")
            queue_btn.setToolTip(tr("ctx.add_to_queue"))
            queue_btn.setIcon(_icons.icon("list", 14, _tk(self._theme)["muted"]))
            queue_btn.setAutoRaise(True)
            queue_btn.clicked.connect(lambda _c, rr=r: self.enqueue_requested.emit(rr))
            al.addWidget(play_btn)
            al.addWidget(queue_btn)
            self.table.setCellWidget(row, 5, actions)
            self._set_row_actions_opacity(row, 0.5)
            if self.page == 0 and self._sort_col == -1 and row == 0:
                title.setData(_RECOMMENDED_ROLE, "true")  # 1ʳᵉ résultat = pertinence daemon
        self.page_label.setText(tr("pager.page").format(cur=self.page + 1, total=pages))
        self.prev_btn.setEnabled(self.page > 0)
        self.next_btn.setEnabled(self.page < pages - 1)
        self.table.horizontalHeader().setSortIndicator(self._sort_col if self._sort_col >= 0 else -1,
                                                        Qt.SortOrder.DescendingOrder if self._sort_desc else Qt.SortOrder.AscendingOrder)

    # --- état des sections (repli / carrousel vs grille) ----------------------

    def _on_section_toggled(self, key: str, expanded: bool) -> None:
        self._collapsed[key] = not expanded

    def _on_grid_toggled(self, key: str, grid: bool) -> None:
        self._grid_mode[key] = grid
        self._apply_grid_flow(key)
        self._adjust_heights()

    def _apply_grid_flow(self, key: str) -> None:
        """Carrousel (défaut) = une ligne horizontale scrollable ; grille = wrap vertical."""
        grid = {
            "local": self.local_grid,
            "media": self.grid,
            "anime": self.anime_grid,
            "home_trends": self.trend_grid,
        }.get(key)
        if grid is None:
            return
        grid.set_grid_mode(bool(self._grid_mode.get(key, False)))  # grille pleine largeur / carrousel (2026-12-14)
        grid.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # scroll externe (QScrollArea parent)

    def _claim_open(self, key: str, delay: float = 0.5) -> bool:
        """Debounce : un double-clic émet 2-3 signaux (clicked x2 + activated) -> 1 ouverture."""
        now = time.monotonic()
        if now - self._last_open.get(key, 0.0) < delay:
            return False
        self._last_open[key] = now
        return True

    def _adjust_heights(self) -> None:
        """Grilles/tables dans un QScrollArea : hauteur fixe calculee (cols selon largeur).

        Carrousel = hauteur d'une seule carte ; grille complète = lignes selon largeur.
        """
        for key, grid, items in (
            ("local", self.local_grid, self._local_results),
            ("media", self.grid, self._filtered_tmdb()),
            ("anime", self.anime_grid, self.anime_results),
        ):
            n = len(items)
            if not n or self._collapsed.get(key):
                continue
            card = grid.card_size()  # dynamique en mode grille (2026-12-14)
            if self._grid_mode.get(key):
                cols = max(1, (self.scroll.viewport().width() - 8) // (card.width() + 16))
                rows = -(-n // cols)
                grid.setFixedHeight(rows * (card.height() + 16))
            else:
                grid.setFixedHeight(card.height() + 8)  # carrousel : une ligne
        if not self._collapsed.get("raw"):
            self.table.setFixedHeight(min(self.table.rowCount(), RAW_MAX_ROWS) * 30 + 36)
        # accueil : grille des tendances
        n_trends = self.trend_grid.count()
        if n_trends and not self._collapsed.get("home_trends"):
            tcard = self.trend_grid.card_size()
            if self._grid_mode.get("home_trends"):
                hcols = max(1, (self.home_scroll.viewport().width() - 56) // (tcard.width() + 16))
                rows = -(-n_trends // hcols)
                self.trend_grid.setFixedHeight(rows * (tcard.height() + 16))
            else:
                self.trend_grid.setFixedHeight(tcard.height() + 8)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._adjust_heights()

    def set_theme(self, theme: str) -> None:
        """Propagates the theme to thumbnails/cards and the resume hero (F12)."""
        self._theme = theme
        self.loader.set_theme(theme)
        self.resume_hero.set_theme(theme)
        self._retheme_cards()  # u12 : recompose les cartes existantes avec le nouveau thème

    def _retheme_cards(self) -> None:
        """u12 : recompose l'icône de chaque carte affichée avec self._theme (changement de
        thème à chaud), depuis le pixmap en cache mémoire du loader ou le placeholder."""
        for grid, thumb_map, _chip_fn in self._card_grids:
            for item in list(thumb_map.values()):
                self._card_icon(grid, item)

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        if key.startswith("resume:"):  # backdrop du hero « Reprendre » de la home
            self.resume_hero.set_backdrop(pix)
            return
        for grid, thumb_map, _chip_fn in self._card_grids:
            item = thumb_map.get(key)
            if item is not None:
                self._card_icon(grid, item)

    def enqueue_row(self, row: int) -> None:
        """Emet enqueue_requested pour le torrent de la ligne `row` (testable sans menu)."""
        item = self.table.item(row, 0)
        result = item.data(Qt.ItemDataRole.UserRole) if item else None
        if isinstance(result, TorrentResult):
            self.enqueue_requested.emit(result)

    def _set_row_actions_opacity(self, row: int, opacity: float) -> None:
        """Opacite du widget d'actions inline d'une ligne (0.35 repos, 1.0 hover)."""
        w = self.table.cellWidget(row, 5)
        if w is None:
            return
        eff = w.graphicsEffect()
        if not isinstance(eff, QGraphicsOpacityEffect):
            eff = QGraphicsOpacityEffect(w)
            w.setGraphicsEffect(eff)
        eff.setOpacity(opacity)

    def eventFilter(self, obj, event) -> bool:
        try:
            is_viewport = obj is self.table.viewport()
        except RuntimeError:
            return super().eventFilter(obj, event)  # table C++ deja supprimee (teardown)
        if is_viewport and event.type() in (
            QEvent.Type.HoverEnter, QEvent.Type.HoverLeave, QEvent.Type.HoverMove,
        ):
            row = self.table.rowAt(event.position().toPoint().y())
            for r in range(self.table.rowCount()):
                self._set_row_actions_opacity(r, 1.0 if r == row else 0.5)
        return super().eventFilter(obj, event)

    def _apply_raw_columns(self, columns) -> None:
        """Applique la visibilite persistee des colonnes de la grille torrents (lot C)."""
        visible = set(columns or [])
        for col, key in _RAW_COL_KEYS.items():
            self.table.setColumnHidden(col, key not in visible)

    def _build_raw_header_menu(self) -> QMenu:
        """Menu clic droit sur l'en-tete : colonnes masquables."""
        menu = QMenu(self)
        title = menu.addAction(tr("streams.columns"))
        title.setEnabled(False)
        for col in _RAW_COL_KEYS:
            act = menu.addAction(tr(_RAW_COL_LABELS[col]))
            act.setCheckable(True)
            act.setChecked(not self.table.isColumnHidden(col))
            act.setData(col)
        return menu

    def _apply_raw_header_menu(self, menu) -> None:
        """Applique les cases cochees du menu en-tete et persiste search_columns."""
        visible = []
        for act in menu.actions():
            col = act.data()
            if not isinstance(col, int) or isinstance(col, bool):
                continue
            self.table.setColumnHidden(col, not act.isChecked())
            if act.isChecked():
                visible.append(_RAW_COL_KEYS[col])
        from ..config import save_settings
        settings = load_settings()
        settings.search_columns = visible
        save_settings(settings)

    def _on_raw_header_menu(self, pos) -> None:
        menu = self._build_raw_header_menu()
        chosen = menu.exec(self.table.horizontalHeader().mapToGlobal(pos))
        if chosen is not None and isinstance(chosen.data(), int):
            self._apply_raw_header_menu(menu)

    def _build_raw_context_menu(self, result: TorrentResult) -> QMenu:
        """Menu contextuel d'une ligne torrent (testable sans exec)."""
        from ..providers.policy import provider_home_url
        menu = QMenu(self)
        act_play = menu.addAction(tr("ctx.play_now"))
        act_queue = menu.addAction(tr("ctx.add_to_queue"))
        menu.addSeparator()
        act_magnet = menu.addAction(tr("ctx.copy_magnet"))
        act_title = menu.addAction(tr("ctx.copy_title"))
        act_page = menu.addAction(tr("ctx.open_provider_page"))
        act_page.setEnabled(provider_home_url(result.source) is not None)
        menu.addSeparator()
        act_exclude = menu.addAction(tr("ctx.exclude_provider"))
        act_play.setData("play")
        act_queue.setData("queue")
        act_magnet.setData("magnet")
        act_title.setData("title")
        act_page.setData("page")
        act_exclude.setData("exclude")
        return menu

    def _on_raw_context_menu(self, pos) -> None:
        item = self.table.itemAt(pos)
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(result, TorrentResult):
            return
        menu = self._build_raw_context_menu(result)
        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        action = chosen.data()
        if action == "play":
            self.play_requested.emit(result)
        elif action == "queue":
            self.enqueue_requested.emit(result)
        elif action == "magnet":
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.clipboard().setText(result.uri)
        elif action == "title":
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.clipboard().setText(result.title)
        elif action == "page":
            from ..providers.policy import provider_home_url
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            home = provider_home_url(result.source)
            if home:
                QDesktopServices.openUrl(QUrl(home))
        elif action == "exclude":
            from ..providers.policy import exclude_provider
            if exclude_provider(result.source):
                self._excluded_sources.add(result.source)
                self._render()

    def _on_open_local(self) -> None:
        if not self._claim_open("local"):
            return
        item = self.local_grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(result, TorrentResult):
            if result.uri:
                self.play_requested.emit(result)  # entree bibliothèque : lecture directe
            else:
                self.open_media.emit(result)  # œuvre sans lecture en cours : ouvrir la fiche

    def _on_open_media(self) -> None:
        if not self._claim_open("media"):
            return
        item = self.grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(result, TorrentResult):
            self.open_media.emit(result)  # la page detail appartient a MainWindow

    def _on_open_anime(self) -> None:
        if not self._claim_open("anime"):
            return
        item = self.anime_grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(result, TorrentResult):
            self.open_media.emit(result)

    def _on_open_raw(self) -> None:
        if not self._claim_open("raw"):
            return
        item = self.table.item(self.table.currentRow(), 0)
        result = item.data(Qt.ItemDataRole.UserRole) if item else None
        if isinstance(result, TorrentResult):
            self.play_requested.emit(result)  # torrent direct : lecture immediate
