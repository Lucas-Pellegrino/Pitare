"""Onglet Anime : catalogue AniList en grille de cards.

Chaque entree est resolue en tmdb_id via le daemon TMDB (cache disque) pour
etre ouverte dans la MediaDetailPage partagee ; sans match TMDB, la fiche
utilise la recherche torrent texte (voir media_detail_page).
"""

from __future__ import annotations

import datetime
import logging
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..anime import (
    AniListError,
    TmdbResolver,
    anime_to_result,
    browse_anime,
    genre_collection,
)
from ..config import default_config_dir
from ..daemon.client import ElementumClient
from ..i18n import tr
from .carousel import CarouselList
from .flow_layout import FlowLayout
from .thumbnails import CARD_SIZE, ThumbnailLoader, compose_card, placeholder_pixmap

log = logging.getLogger(__name__)

PAGE_SIZE = 24

LISTS = [
    ("anime.list.popular", {"sort": "POPULARITY_DESC"}),
    ("anime.list.trending", {"sort": "TRENDING_DESC"}),
    # 'Saison en cours' = saison AniList courante + statut RELEASING (vraiment a l'antenne)
    ("anime.list.season", {"sort": "TRENDING_DESC", "current_season": True, "status": "RELEASING"}),
    ("anime.list.top", {"sort": "SCORE_DESC"}),
]

# Filtres proposes dans la barre (valeurs = enums AniList, None = "Tous")
FORMATS = [None, "TV", "TV_SHORT", "MOVIE", "SPECIAL", "OVA", "ONA", "MUSIC"]
STATUSES = [None, "RELEASING", "FINISHED", "NOT_YET_RELEASED", "HIATUS", "CANCELLED"]
SOURCES = [None, "ORIGINAL", "MANGA", "LIGHT_NOVEL", "VISUAL_NOVEL", "WEB_NOVEL",
           "VIDEO_GAME", "GAME", "COMIC", "LIVE_ACTION", "OTHER"]
COUNTRIES = [None, "JP", "CN", "KR", "TW"]
SORTS = [
    ("anime.sort.popularity", "POPULARITY_DESC"),
    ("anime.sort.trending", "TRENDING_DESC"),
    ("anime.sort.score", "SCORE_DESC"),
    ("anime.sort.start", "START_DATE_DESC"),
    ("anime.sort.title", "TITLE_ROMAJI"),
    ("anime.sort.episodes", "EPISODES_DESC"),
]
RATING_MIN = [None, 6.0, 7.0, 8.0, 9.0]  # note /10 -> averageScore_greater = note*10

# Saisons AniList : WINTER = jan-mars, SPRING = avr-juin, SUMMER = juil-sept, FALL = oct-dec.
# Le seasonYear est toujours l'annee en cours (decembre 2026 = FALL 2026, pas WINTER 2027).
_SEASON_BY_MONTH = {
    1: "WINTER", 2: "WINTER", 3: "WINTER",
    4: "SPRING", 5: "SPRING", 6: "SPRING",
    7: "SUMMER", 8: "SUMMER", 9: "SUMMER",
    10: "FALL", 11: "FALL", 12: "FALL",
}


def _current_season() -> tuple[int, str]:
    now = datetime.date.today()
    return now.year, _SEASON_BY_MONTH[now.month]


class _FetchWorker(QThread):
    """Chargement AniList dans un thread : l'UI ne doit pas geler."""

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
        except Exception as exc:  # toute erreur -> failed (sinon l'UI reste bloquee sur "Chargement...")
            if not self.cancelled:
                if not isinstance(exc, AniListError):
                    log.exception("fetch anime")
                self.failed.emit(str(exc))


class AnimeTab(QWidget):
    open_media = Signal(object)  # fiche anime -> page detail partagee de MainWindow

    def __init__(self, client: ElementumClient, cache_dir=None) -> None:
        super().__init__()
        self._graveyard: list = []  # workers annulés : ref gardée jusqu'à leur fin réelle
        self.client = client
        cache_dir = Path(cache_dir) if cache_dir else default_config_dir() / "anime"
        self.resolver = TmdbResolver(client, cache_dir / "tmdb_cache.json")
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs")
        self.loader.loaded.connect(self._on_thumbnail)
        self._thumb_items: dict[str, object] = {}  # cle vignette -> item de la grille (O(1))
        self.entries: list = []
        self.page = 0
        self._worker: _FetchWorker | None = None
        self.destroyed.connect(self.stop)  # jamais de QThread detruit en vol (abort du process)
        self.destroyed.connect(self.loader.stop)  # stoppe aussi les fetchs de vignettes en vol

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.list_filter = QComboBox()
        self.list_filter.addItems([tr(key) for key, _ in LISTS])
        self.list_filter.currentIndexChanged.connect(self.reload)
        bar.addWidget(self.list_filter)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(tr("anime.search.placeholder"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMaximumWidth(280)
        self.search_edit.returnPressed.connect(self._on_search)
        bar.addWidget(self.search_edit)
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

        # --- ligne de filtres (tous les filtres de Page.media, cote AniList) ---
        fbar = FlowLayout()
        fbar.setSpacing(8)

        def _combo(values, label_key):
            fbar.addWidget(QLabel(tr(label_key)))
            cb = QComboBox()
            for v in values:
                cb.addItem(tr("anime.filter.all") if v is None else str(v), v)
            cb.currentIndexChanged.connect(self.reload)
            fbar.addWidget(cb)
            return cb

        self.format_filter = _combo(FORMATS, "anime.filter.format")
        self.status_filter = _combo(STATUSES, "anime.filter.status")
        fbar.addWidget(QLabel(tr("anime.filter.genre")))
        self.genre_filter = QComboBox()
        self.genre_filter.addItem(tr("anime.filter.all"), None)
        self.genre_filter.currentIndexChanged.connect(self.reload)
        fbar.addWidget(self.genre_filter)
        fbar.addWidget(QLabel(tr("anime.filter.year")))
        self.year_filter = QLineEdit()
        self.year_filter.setPlaceholderText(tr("anime.filter.year.placeholder"))
        self.year_filter.setMaximumWidth(90)
        # debounce 400 ms : textChanged -> reload ferait 1 requete AniList par touche (rate-limit)
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(400)
        self._filter_timer.timeout.connect(self.reload)
        self.year_filter.textChanged.connect(lambda _=None: self._filter_timer.start())
        fbar.addWidget(self.year_filter)
        fbar.addWidget(QLabel(tr("anime.filter.rating")))
        self.rating_filter = QComboBox()
        self.rating_filter.addItem(tr("anime.filter.all"), None)
        for note in RATING_MIN[1:]:
            self.rating_filter.addItem(f"≥ {note:g}", note)
        self.rating_filter.currentIndexChanged.connect(self.reload)
        fbar.addWidget(self.rating_filter)
        fbar.addWidget(QLabel(tr("anime.filter.sort")))
        self.sort_filter = QComboBox()
        for key, val in SORTS:
            self.sort_filter.addItem(tr(key), val)
        self.sort_filter.currentIndexChanged.connect(self.reload)
        fbar.addWidget(self.sort_filter)
        self.advanced_btn = QPushButton(tr("anime.filter.advanced"))
        self.advanced_btn.setObjectName("secondary")
        self.advanced_btn.setCheckable(True)
        self.advanced_btn.toggled.connect(self._toggle_advanced)
        fbar.addWidget(self.advanced_btn)
        fbar.addStretch(1)
        layout.addLayout(fbar)

        # --- panneau avance (repliable) ---
        self.advanced_panel = QWidget()
        abar = FlowLayout(self.advanced_panel)
        abar.setContentsMargins(0, 0, 0, 0)
        abar.setSpacing(8)
        abar.addWidget(QLabel(tr("anime.filter.source")))
        self.source_filter = QComboBox()
        for v in SOURCES:
            self.source_filter.addItem(tr("anime.filter.all") if v is None else v, v)
        self.source_filter.currentIndexChanged.connect(self.reload)
        abar.addWidget(self.source_filter)
        abar.addWidget(QLabel(tr("anime.filter.country")))
        self.country_filter = QComboBox()
        for v in COUNTRIES:
            self.country_filter.addItem(tr("anime.filter.all") if v is None else v, v)
        self.country_filter.currentIndexChanged.connect(self.reload)
        abar.addWidget(self.country_filter)
        abar.addWidget(QLabel(tr("anime.filter.tag")))
        self.tag_filter = QLineEdit()
        self.tag_filter.setPlaceholderText(tr("anime.filter.tag.placeholder"))
        self.tag_filter.setMaximumWidth(140)
        self.tag_filter.textChanged.connect(lambda _=None: self._filter_timer.start())
        abar.addWidget(self.tag_filter)
        abar.addWidget(QLabel(tr("anime.filter.duration")))
        self.duration_filter = QSpinBox()
        self.duration_filter.setRange(0, 1000)
        self.duration_filter.setSpecialValueText(tr("anime.filter.all"))
        self.duration_filter.valueChanged.connect(self.reload)
        abar.addWidget(self.duration_filter)
        abar.addWidget(QLabel(tr("anime.filter.episodes")))
        self.episodes_filter = QSpinBox()
        self.episodes_filter.setRange(0, 2000)
        self.episodes_filter.setSpecialValueText(tr("anime.filter.all"))
        self.episodes_filter.valueChanged.connect(self.reload)
        abar.addWidget(self.episodes_filter)
        self.adult_check = QCheckBox(tr("anime.filter.adult"))
        self.adult_check.toggled.connect(self.reload)
        abar.addWidget(self.adult_check)
        abar.addStretch(1)
        self.advanced_panel.setVisible(False)
        layout.addWidget(self.advanced_panel)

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
        layout.addWidget(self.grid, 1)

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
        layout.addLayout(pager)

        self._genre_worker: _FetchWorker | None = None
        self.reload()
        self._start_genres()

    def _start_genres(self) -> None:
        """Charge la liste des genres AniList en arriere-plan (GenreCollection)."""
        worker = _FetchWorker(lambda: genre_collection())
        worker.done.connect(self._on_genres)
        worker.failed.connect(lambda msg: None)  # sans genres, le filtre reste sur 'Tous'
        self._genre_worker = worker
        worker.start()

    def _on_genres(self, genres: list) -> None:
        self._genre_worker = None
        current = self.genre_filter.currentData()
        self.genre_filter.blockSignals(True)
        for g in genres:
            self.genre_filter.addItem(g, g)
        idx = self.genre_filter.findData(current)
        self.genre_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self.genre_filter.blockSignals(False)

    def stop(self) -> None:
        """Annule coopérativement les workers en cours (jamais terminate() :
        un QThread détruit en vol fait avorter le process)."""
        from .workers import cancel_worker

        graveyard = getattr(self, "_graveyard", None)
        if graveyard is None:
            graveyard = self._graveyard = []
        for attr in ("_worker", "_genre_worker"):
            worker = getattr(self, attr, None)
            setattr(self, attr, None)
            cancel_worker(worker, graveyard)

    def _collect_filters(self) -> dict:
        """Filtres actifs -> args GraphQL de Page.media (voir MEDIA_FILTER_ARGS)."""
        filters = {
            "format": self.format_filter.currentData(),
            "status": self.status_filter.currentData(),
            "genre": self.genre_filter.currentData(),
            "source": self.source_filter.currentData(),
            "countryOfOrigin": self.country_filter.currentData(),
            "tag": self.tag_filter.text().strip() or None,
            "duration_greater": self.duration_filter.value() or None,
            "episodes_greater": self.episodes_filter.value() or None,
            "isAdult": True if self.adult_check.isChecked() else False,
        }
        year = self.year_filter.text().strip()
        if year.isdigit():
            filters["seasonYear"] = int(year)
        rating = self.rating_filter.currentData()
        if rating:
            filters["averageScore_greater"] = int(float(rating) * 10)  # AniList: score sur 0-100
        return {k: v for k, v in filters.items() if v is not None}

    def _toggle_advanced(self, checked: bool) -> None:
        self.advanced_panel.setVisible(checked)

    def reload(self) -> None:
        if self._worker is not None:
            if self._worker.isRunning():
                return
            self._release_worker()  # worker fini mais signal pas encore traite
        self.page = 0
        _, kwargs = LISTS[self.list_filter.currentIndex()]
        kwargs = dict(kwargs)
        preset_filters = {}
        if kwargs.pop("current_season", False):
            year, season = _current_season()
            preset_filters = {"seasonYear": year, "season": season}
        preset_status = kwargs.pop("status", None)
        if preset_status:
            preset_filters["status"] = preset_status
        sort = self.sort_filter.currentData() or kwargs.get("sort", "POPULARITY_DESC")
        search = self.search_edit.text().strip()
        filters = self._collect_filters()
        filters.update(preset_filters)  # le preset (saison en cours) prime sur le filtre statut manuel
        self.grid.clear()  # m17 : pas d'ancienne grille pendant le chargement
        self._thumb_items.clear()
        self.count_label.setText(tr("anime.loading"))
        self._start(lambda: browse_anime(page=1, per_page=100, sort=sort, search=search, filters=filters))

    def _on_search(self) -> None:
        self.reload()  # la recherche texte passe aussi par browse_anime (search + filtres)

    def _start(self, fn) -> None:
        worker = _FetchWorker(fn)
        worker.done.connect(self._on_loaded)
        worker.failed.connect(self._on_failed)
        self._worker = worker
        worker.start()

    def _release_worker(self) -> None:
        """Annule le worker proprement : la ref part dans le graveyard jusqu'a sa fin
        reelle (jamais de wait+lache -> le GC ne detruit pas un QThread en cours)."""
        from .workers import cancel_worker

        worker, self._worker = self._worker, None
        cancel_worker(worker, self._graveyard)

    def _on_loaded(self, entries: list) -> None:
        self._release_worker()
        self.entries = entries
        self._render_page()

    def _on_failed(self, message: str) -> None:
        self._release_worker()
        self.entries = []
        self.count_label.setText(tr("anime.error").format(exc=message))
        self.retry_btn.setVisible(True)  # proposer de reessayer
        self._render_page()

    def _render_page(self) -> None:
        items = self.entries
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.page = min(self.page, pages - 1)
        self.grid.clear()
        self._thumb_items.clear()
        for e in items[self.page * PAGE_SIZE:(self.page + 1) * PAGE_SIZE]:
            tmdb_id = self.resolver.resolve(e)
            r = anime_to_result(e, tmdb_id)
            item = QListWidgetItem()
            item.setSizeHint(CARD_SIZE + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip(r.title)
            self.grid.addItem(item)
            self._thumb_items[r.title] = item
            item.setIcon(compose_card(placeholder_pixmap(r.title), r.title, ""))
            if e.cover:
                self.loader.request(r.title, e.cover, r.title)
        self.page_label.setText(tr("pager.page").format(cur=self.page + 1, total=pages))
        self.prev_btn.setEnabled(self.page > 0)
        self.next_btn.setEnabled(self.page < pages - 1)
        self.count_label.setText(tr("anime.count").format(n=len(items)))

    def _prev_page(self) -> None:
        if self.page > 0:
            self.page -= 1
            self._render_page()

    def _next_page(self) -> None:
        self.page += 1
        self._render_page()

    def _on_open(self) -> None:
        item = self.grid.currentItem()
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if result is not None:
            self.open_media.emit(result)

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        item = self._thumb_items.get(key)
        if item is None:
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        item.setIcon(compose_card(pix, result.title, result.quality))
