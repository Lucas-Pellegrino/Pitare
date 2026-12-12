"""Onglet Catalogue : listes TMDB officielles en grille de cartes (gauche) +
page detail plein ecran MediaDetailPage pour la navigation fiche -> saisons -> episodes -> streams."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import default_config_dir
from ..daemon.client import DaemonError, ElementumClient, TorrentResult
from ..i18n import tr
from .carousel import CarouselList
from .flow_layout import FlowLayout
from .thumbnails import CARD_SIZE, ThumbnailLoader, card_flags, compose_card, placeholder_pixmap

# Listes TMDB par onglet : "movies" (Films) et "shows" (Séries / TV) — le daemon
# ne connaît que ces deux kinds (api/movies/lists, api/shows/lists).
LISTS_BY_KIND = {
    "movies": [
        ("catalog.list.movies.popular", "popular"),
        ("catalog.list.movies.trending", "trending"),
        ("catalog.list.movies.top_rated", "top_rated"),
        ("catalog.list.movies.now_playing", "now_playing"),
        ("catalog.list.movies.upcoming", "upcoming"),
        ("catalog.list.movies.trakt_trending", "trakt:trending"),
        ("catalog.list.movies.trakt_anticipated", "trakt:anticipated"),
    ],
    "shows": [
        ("catalog.list.shows.popular", "popular"),
        ("catalog.list.shows.trending", "trending"),
        ("catalog.list.shows.top_rated", "top_rated"),
        ("catalog.list.shows.on_the_air", "on_the_air"),
        ("catalog.list.shows.trakt_trending", "trakt:trending"),
        ("catalog.list.shows.trakt_watched", "trakt:watched"),
    ],
}

PAGE_SIZE = 24
SERVER_PAGE_LIMIT = 100  # param `limit` envoyé au daemon (ListParam/LimitParam)

# Les genres ne sont plus hardcodes (union films + series) : ils viennent de
# GET /api/{kind}/genres?lang (client.genres(kind), localises par kind), charges
# en arriere-plan au __init__ (_start_genres) et mis en cache par kind.


def _year_of(r) -> str:
    extra = r.extra if isinstance(r.extra, dict) else {}
    year = extra.get("year")
    if year:
        return str(year)
    date = extra.get("release_date") or extra.get("first_air_date") or ""
    return str(date)[:4]


def _rating_of(r) -> float:
    extra = r.extra if isinstance(r.extra, dict) else {}
    try:
        return float(extra.get("rating") or extra.get("vote_average") or 0)
    except (TypeError, ValueError):
        return 0.0


class _ListWorker(QThread):
    """Chargement d'une liste TMDB dans un thread : l'UI ne doit pas geler."""

    done = Signal(list)
    failed = Signal(str)

    def __init__(self, fn) -> None:
        super().__init__()
        self._fn = fn
        self.cancelled = False

    def run(self) -> None:
        try:
            result = self._fn()
            if not self.cancelled:
                self.done.emit(result)
        except Exception as exc:  # toute erreur -> failed (sinon l'UI reste bloquée sur "chargement")
            if not self.cancelled:
                self.failed.emit(str(exc))


class CatalogueWidget(QWidget):
    play_requested = Signal(object)
    open_media = Signal(object)  # fiche media -> page detail partagee de MainWindow

    _GENRE_CACHE: dict = {}  # kind -> genres deja fetches (pas de refetch au switch Films/Series)

    def __init__(self, client: ElementumClient, kind: str = "movies") -> None:
        super().__init__()
        self._graveyard: list = []  # workers annulés : ref gardée jusqu'à leur fin réelle
        self.client = client
        self.kind = kind if kind in LISTS_BY_KIND else "movies"
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs")
        self.loader.loaded.connect(self._on_thumbnail)
        self._thumb_items: dict[str, object] = {}  # cle vignette -> item de la grille (O(1))
        self.all_results: list[TorrentResult] = []
        self.page = 0
        self.server_page = 0  # dernière page serveur chargée (param page)
        self.server_exhausted = False  # True quand le serveur n'a plus de résultats
        self._worker: _ListWorker | None = None
        self._loaded = False  # chargement lazy : au premier affichage de l'onglet
        self.destroyed.connect(self.stop)  # jamais de QThread detruit en vol (abort du process)
        self.destroyed.connect(self.loader.stop)  # stoppe aussi les fetchs de vignettes en vol

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addWidget(QLabel(tr("catalog.list")))
        self.list_filter = QComboBox()
        self.list_filter.addItems([tr(key) for key, _ in LISTS_BY_KIND[self.kind]])
        self.list_filter.currentIndexChanged.connect(self.reload)
        bar.addWidget(self.list_filter)
        bar.addStretch(1)
        layout.addLayout(bar)
        # le compteur vit dans la ligne des filtres (A12) : jamais rogné par la 1re ligne

        # filtres sur une seconde ligne : FlowLayout pour wrapper si la fenetre est etroite
        bar = FlowLayout()
        bar.setSpacing(8)
        bar.addWidget(QLabel(tr("filter.genre") + " :"))
        self.genre_filter = QComboBox()
        self.genre_filter.addItem(tr("filter.genre.all"), None)  # peuplee depuis l'API (_start_genres)
        # genre/année partent côté serveur (by_genre + year) : ils rechargent la liste
        self.genre_filter.currentIndexChanged.connect(self.reload)
        bar.addWidget(self.genre_filter)

        bar.addWidget(QLabel(tr("filter.year") + " :"))
        self.year_filter = QSpinBox()
        self.year_filter.setRange(1870, 2100)  # bornes validees cote serveur (catalog.go)
        self.year_filter.setSpecialValueText(tr("filter.year.all"))  # value == minimum -> "Toutes"
        self.year_filter.setMaximumWidth(110)
        # connect apres setRange : pas de valueChanged parasite pendant le __init__
        self.year_filter.valueChanged.connect(self.reload)
        bar.addWidget(self.year_filter)

        bar.addWidget(QLabel(tr("filter.rating") + " :"))
        self.rating_filter = QComboBox()
        self.rating_filter.addItem(tr("filter.rating.all"), None)
        for note in (6.0, 7.0, 8.0, 9.0):
            self.rating_filter.addItem(f"≥ {note:g}", note)
        self.rating_filter.currentIndexChanged.connect(self._render_page)
        bar.addWidget(self.rating_filter)

        self.sort_order = QComboBox()
        self.sort_order.addItems([tr("filter.sort.relevance"), tr("filter.sort.title"), tr("filter.sort.year"), tr("filter.sort.rating")])
        self.sort_order.currentIndexChanged.connect(self._render_page)
        bar.addWidget(QLabel(tr("filter.sort") + " :"))
        bar.addWidget(self.sort_order)
        bar.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("subtitle")
        bar.addWidget(self.count_label)
        self.retry_btn = QPushButton(tr("panel.retry"))
        self.retry_btn.setObjectName("secondary")
        self.retry_btn.setVisible(False)
        self.retry_btn.clicked.connect(self.reload)
        bar.addWidget(self.retry_btn)
        layout.addLayout(bar)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)

        left = QWidget()
        llayout = QVBoxLayout(left)
        llayout.setContentsMargins(0, 0, 0, 0)
        llayout.setSpacing(8)
        self.grid = CarouselList()
        self.grid.setObjectName("cardGrid")
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setFlow(QListWidget.Flow.TopToBottom)  # vraie grille qui wrappe
        self.grid.setWrapping(True)
        self.grid.setDragDropMode(QListWidget.DragDropMode.NoDragDrop)  # les cartes ne se deplacent pas
        self.grid.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # la grille s'ajuste en largeur
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setIconSize(CARD_SIZE)
        self.grid.setSpacing(16)
        self.grid.setWordWrap(True)
        self.grid.clicked.connect(self._on_open)
        self.grid.itemActivated.connect(self._on_open)  # Entrée clavier
        llayout.addWidget(self.grid, 1)

        pager = QHBoxLayout()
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
        llayout.addLayout(pager)
        self.stack.addWidget(left)
        # pas de reload() ici : le chargement est lazy (ensure_loaded à l'ouverture de l'onglet)
        self._genre_worker: _ListWorker | None = None
        self._start_genres()  # genres /api/{kind}/genres en arriere-plan (cache par kind)

    def ensure_loaded(self) -> None:
        """Charge la liste courante une seule fois, à l'ouverture de l'onglet.
        En cas d'échec, _loaded reste False : la prochaine ouverture retente."""
        if self._loaded:
            return
        self.reload()

    def _start_genres(self) -> None:
        """Charge les genres localises depuis /api/{kind}/genres (client.genres) en
        arriere-plan ; mis en cache par kind pour ne pas refetch au switch Films/Séries."""
        cached = self._GENRE_CACHE.get(self.kind)
        if cached is not None:
            self._on_genres(cached)
            return
        from .workers import bind_worker

        worker = _ListWorker(lambda: self.client.genres(self.kind))
        worker.done.connect(self._on_genres)
        worker.failed.connect(lambda msg: None)  # sans genres, la combo reste sur "Tous"
        bind_worker(self, "_genre_worker", worker)  # ref gardee jusqu'au 'finished' reel (jamais de QThread detruit en vol)
        worker.start()

    def _on_genres(self, genres: list) -> None:
        """Peuple la combo genre (item 0 "Tous" conserve, selection courante restauree)."""
        if not genres:
            return
        self._GENRE_CACHE[self.kind] = list(genres)
        current = self.genre_filter.currentData()
        self.genre_filter.blockSignals(True)
        while self.genre_filter.count() > 1:  # garde l'item 0 "Tous", vide le reste
            self.genre_filter.removeItem(self.genre_filter.count() - 1)
        for g in genres:
            if isinstance(g, dict) and g.get("id") is not None:
                self.genre_filter.addItem(str(g.get("name") or g["id"]), g["id"])
        idx = self.genre_filter.findData(current)
        self.genre_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self.genre_filter.blockSignals(False)

    def stop(self) -> None:
        """Arrete le worker en cours (appele a la fermeture de la fenetre :
        un QThread detruit en vol fait avorter le process)."""
        from .workers import cancel_worker

        worker, self._worker = self._worker, None
        cancel_worker(worker, self._graveyard)
        gworker, self._genre_worker = self._genre_worker, None
        cancel_worker(gworker, self._graveyard)  # le worker des genres aussi

    def reload(self) -> None:
        """Recharge la liste depuis la page 1 du serveur (changement de liste,
        de genre ou d'année)."""
        if self._worker is not None and self._worker.isRunning():
            self._release_worker()  # annulation coopérative (graveyard), puis on relance avec l'état courant
        self.page = 0
        self.server_page = 0
        self.server_exhausted = False
        self.all_results = []
        self._load_server_page(first=True)

    def _load_server_page(self, first: bool = False) -> None:
        """Charge une page serveur de la liste courante.

        - entrée `trakt:<chart>` -> /api/trakt/{kind}/lists/<chart>
        - genre ou année renseigné -> liste `by_genre` avec params genre/year côté serveur
        - sinon -> liste TMDB choisie, avec page/limit
        """
        if self._worker is not None and self._worker.isRunning():
            return
        _, list_name = LISTS_BY_KIND[self.kind][self.list_filter.currentIndex()]
        genre_id = self.genre_filter.currentData()
        # value == minimum -> "Toutes" -> pas de filtre année côté serveur
        year = None if self.year_filter.value() == self.year_filter.minimum() else self.year_filter.value()
        if list_name.startswith("trakt:"):
            chart = list_name.split(":", 1)[1]
            kind = "shows" if self.kind == "shows" else "movies"
            fn = lambda: self.client.trakt(kind, chart, page=self.server_page + 1)
        elif genre_id is not None or year is not None:
            fn = lambda: self.client.list(self.kind, "by_genre", genre=genre_id, year=year,
                                         page=self.server_page + 1, limit=SERVER_PAGE_LIMIT)
        else:
            fn = lambda: self.client.list(self.kind, list_name,
                                         page=self.server_page + 1, limit=SERVER_PAGE_LIMIT)
        self.grid.clear()  # m17 : pas d'ancienne grille pendant le chargement
        self._thumb_items.clear()
        self.count_label.setText(tr("catalog.loading"))
        self.list_filter.setEnabled(False)
        worker = _ListWorker(fn)
        worker.done.connect(lambda results, first=first: self._on_server_page(results, first))
        worker.failed.connect(self._on_list_failed)
        self._worker = worker
        worker.start()

    def _on_server_page(self, results: list, first: bool) -> None:
        self._release_worker()
        self.server_page += 1
        if len(results) < SERVER_PAGE_LIMIT:
            self.server_exhausted = True
        if first:
            self.all_results = list(results)
        else:
            self.all_results += list(results)
        self._loaded = True
        self.list_filter.setEnabled(True)
        self._render_page()

    def _release_worker(self) -> None:
        """Annule le worker proprement : la ref part dans le graveyard jusqu'a sa fin
        reelle (jamais de wait+lache -> le GC ne detruit pas un QThread en cours)."""
        from .workers import cancel_worker

        worker, self._worker = self._worker, None
        cancel_worker(worker, self._graveyard)

    def _on_list_failed(self, message: str) -> None:
        self._release_worker()
        self.list_filter.setEnabled(True)
        self.all_results = []
        self.count_label.setText(tr("catalog.error").format(exc=message))
        self.retry_btn.setVisible(True)
        self.retry_btn.setVisible(False)
        self._render_page()

    def _filtered(self) -> list[TorrentResult]:
        # genre et année sont filtrés côté serveur (by_genre + year) : plus de filtrage local ici
        rating_min = self.rating_filter.currentData()
        items = [r for r in self.all_results
                 if rating_min is None or _rating_of(r) >= float(rating_min)]
        sort = self.sort_order.currentText()
        if sort == tr("filter.sort.title"):
            items.sort(key=lambda r: r.title.lower())
        elif sort == tr("filter.sort.year"):
            items.sort(key=lambda r: _year_of(r), reverse=True)
        elif sort == tr("filter.sort.rating"):
            items.sort(key=_rating_of, reverse=True)
        return items

    def _render_page(self) -> None:
        items = self._filtered()
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.page = min(self.page, pages - 1)
        self.grid.clear()
        self._thumb_items.clear()
        for r in items[self.page * PAGE_SIZE : (self.page + 1) * PAGE_SIZE]:
            item = QListWidgetItem()
            item.setSizeHint(CARD_SIZE + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip(r.title)
            self.grid.addItem(item)
            self._thumb_items[r.title] = item
            item.setIcon(compose_card(placeholder_pixmap(r.title), r.title, r.quality, **card_flags(r)))
            url = r.extra.get("poster") or r.extra.get("image") or r.extra.get("backdrop") if isinstance(r.extra, dict) else None
            self.loader.request(r.title, url, r.title)
        self.page_label.setText(tr("pager.page").format(cur=self.page + 1, total=pages))
        self.prev_btn.setEnabled(self.page > 0)
        self.next_btn.setEnabled(self.page < pages - 1)
        self.count_label.setText(tr("catalog.count").format(n=len(items)))
        self.list_filter.setEnabled(self._worker is None)

    def _prev_page(self) -> None:
        if self.page > 0:
            self.page -= 1
            self._render_page()

    def _next_page(self) -> None:
        items = self._filtered()
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        if self.page < pages - 1:
            self.page += 1
            self._render_page()
        elif not self.server_exhausted:
            # dernière page client atteinte mais le serveur a encore des résultats
            self._load_server_page()

    def _on_open(self) -> None:
        item = self.grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(result, TorrentResult):
            self.open_media.emit(result)  # la page detail appartient a MainWindow

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        item = self._thumb_items.get(key)
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(result, TorrentResult):
            item.setIcon(compose_card(pix, result.title, result.quality, **card_flags(result)))
