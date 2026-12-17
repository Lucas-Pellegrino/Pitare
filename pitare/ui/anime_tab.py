"""Onglet Anime : catalogue AniList en grille de cards.

Chaque entree est resolue en tmdb_id via le daemon TMDB (cache disque) pour
etre ouverte dans la MediaDetailPage partagee ; sans match TMDB, la fiche
utilise la recherche torrent texte (voir media_detail_page).
"""

from __future__ import annotations

import datetime
import logging
import time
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
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..anime import (
    AniListError,
    TmdbResolver,
    anime_tmdb_params,
    anime_to_result,
    browse_anime,
    browse_anime_page,
    genre_collection,
)
from ..config import default_config_dir
from ..daemon.client import ElementumClient, TorrentResult
from ..i18n import tr
from .card_grid import CardGrid, CardItem
from .filter_chips import FilterChips, filter_pair
from .genre_picker import GenrePicker
from .flow_layout import FlowLayout
from .thumbnails import CARD_SIZE, ThumbnailLoader, card_meta, compose_card, placeholder_pixmap, year_of

log = logging.getLogger(__name__)

PAGE_SIZE = 24

# (clé i18n, source, preset) : source "anilist" (browse AniList) ou "tmdb" (/api/{kind}/discover,
# patch daemon 0004). Une entrée = UNE source : AniList et TMDB ne sont jamais mélangés.
LISTS = [
    ("anime.list.tmdb_recent", "tmdb", {"kind": "shows", "params": {"air_days": 30, "sort": "last_air_date.desc"}}),  # defaut : sorties recentes TMDB
    ("anime.list.popular", "anilist", {"sort": "POPULARITY_DESC"}),
    ("anime.list.trending", "anilist", {"sort": "TRENDING_DESC"}),
    # 'Saison en cours' = saison AniList courante + statut RELEASING (vraiment a l'antenne)
    ("anime.list.season", "anilist", {"sort": "TRENDING_DESC", "current_season": True, "status": "RELEASING"}),
    ("anime.list.top", "anilist", {"sort": "SCORE_DESC"}),
    # TMDB : with_genres=16 (Animation) + with_keywords=210024 ("anime") -> 100% ja (mesuré 2026-12-13)
    ("anime.list.tmdb_popular", "tmdb", {"kind": "shows", "params": {"sort": "popularity.desc"}}),
    ("anime.list.tmdb_top", "tmdb", {"kind": "shows", "params": {"sort": "vote_average.desc"}}),
    ("anime.list.tmdb_movies", "tmdb", {"kind": "movies", "params": {"sort": "popularity.desc"}}),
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

# Sorts TMDB (whitelist sort_by du daemon 0003) : TRENDING/EPISODES AniList n'ont pas d'équivalent.
SORTS_TMDB = [
    ("anime.sort.last_air", "last_air_date.desc"),  # patch daemon 0005 (shows) ; filtré sinon
    ("anime.sort.popularity", "popularity.desc"),
    ("anime.sort.score", "vote_average.desc"),
    ("anime.sort.votes", "vote_count.desc"),
    ("anime.sort.start", "release_date.desc"),
    ("anime.sort.title", "title.asc"),
]


def _fallback_tmdb_sort(sort):
    """last_air_date.* n'est whitelisté que par le patch daemon 0005 (shows) ; un daemon plus
    ancien le remplacerait silencieusement par popularity.desc — fallback explicite côté client."""
    if isinstance(sort, str) and sort.startswith("last_air_date."):
        return "popularity.desc"
    return sort


LANGUAGES = [None, "ja"]  # langue originale (TMDB with_original_language)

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

    done = Signal(object)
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
        self._theme = "dark"  # propagated via set_theme (F12)
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs", theme=self._theme)
        self.loader.loaded.connect(self._on_thumbnail)
        self._thumb_items: dict[str, object] = {}  # cle vignette -> item de la grille (O(1))
        self._last_open: dict[str, float] = {}  # debounce des ouvertures (double-clic = 2 signaux)
        self.entries: list = []
        self.page = 0
        self._anilist_page = 1   # derniere page AniList chargee (per_page = PAGE_SIZE)
        self._pending_page = 1  # page demandee par le fetch en cours (append)
        self._has_more = False   # PageInfo.hasNextPage
        self._total = 0          # PageInfo.total
        self._worker: _FetchWorker | None = None
        self._tmdb_discover = True   # optimiste ; corrigé par /api/discover/params (patch 0004)
        self._tmdb_last_air = True   # optimiste ; corrigé par /api/discover/params (patch 0005)
        self._anime_pool_ok = True   # optimiste ; corrigé par /api/discover/params (patch 0006+)
        self._origins: list[str] = ["FR"]  # pool anime TMDB (patch 0006) ; maj via set_origins
        self._caps_received = False  # caps reçues au moins une fois (même si daemon vieux)
        self._list_fallback_active = False  # la sélection courante résulte d'un fallback auto (caps absentes)
        self._tmdb_page_num = 1      # dernière page TMDB chargée (per_page = PAGE_SIZE)
        self.destroyed.connect(self.stop)  # jamais de QThread detruit en vol (abort du process)
        self.destroyed.connect(self.loader.stop)  # stoppe aussi les fetchs de vignettes en vol

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.list_filter = QComboBox()
        self.list_filter.addItems([tr(key) for key, _, _ in LISTS])
        self.list_filter.currentIndexChanged.connect(self._on_list_changed)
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
        from . import icons as ui_icons
        from .empty_state import ICON_COLOR
        self.filters_btn = QPushButton(tr("catalog.filters"))
        self.filters_btn.setObjectName("secondary")
        self.filters_btn.setCheckable(True)
        self.filters_btn.setIcon(ui_icons.icon("filter", 14, ICON_COLOR))
        self.filters_btn.setToolTip(tr("catalog.filters.tooltip"))
        self.filters_btn.toggled.connect(self._toggle_drawer)
        self._drawer_anims: list = []  # refs vivantes des animations du volet
        bar.addWidget(self.filters_btn)
        self.retry_btn = QPushButton(tr("panel.retry"))
        self.retry_btn.setObjectName("secondary")
        self.retry_btn.setVisible(False)
        self.retry_btn.clicked.connect(self.reload)
        bar.addWidget(self.retry_btn)
        layout.addLayout(bar)

        self.sort_filter = QComboBox()
        for key, val in SORTS:
            self.sort_filter.addItem(tr(key), val)
        self.sort_filter.currentIndexChanged.connect(self.reload)

        # --- volet latéral en SURIMPRESSION (bouton « Filtres ») : la grille ne bouge pas ---
        self.drawer = QWidget(self)
        self.drawer.setObjectName("filterDrawer")
        self.drawer.setFixedWidth(320)
        self.drawer.hide()
        dscroll = QScrollArea()
        dscroll.setObjectName("filterDrawerScroll")
        dscroll.setWidgetResizable(True)
        dscroll.setFrameShape(QScrollArea.Shape.NoFrame)
        dscroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        din = QWidget()
        dlay = QVBoxLayout(din)
        dlay.setContentsMargins(4, 4, 4, 4)
        dlay.setSpacing(8)
        # chips des filtres actifs en tête du volet
        self.chips = FilterChips()
        dlay.addWidget(self.chips)

        # --- filtres (tous les filtres de Page.media, cote AniList) en colonne dans le volet ---
        fbar = QVBoxLayout()
        fbar.setSpacing(8)

        def _combo(values, label_key):
            cb = QComboBox()
            for v in values:
                cb.addItem(tr("anime.filter.all") if v is None else str(v), v)
            cb.currentIndexChanged.connect(self.reload)
            fbar.addWidget(filter_pair(tr(label_key), cb))  # paire indivisible au wrap
            return cb

        self.format_filter = _combo(FORMATS, "anime.filter.format")
        self.status_filter = _combo(STATUSES, "anime.filter.status")
        self.year_filter = QComboBox()
        self.year_filter.addItem(tr("anime.filter.year.all"), None)
        current_year = datetime.date.today().year
        for y in range(current_year, current_year - 6, -1):  # 6 dernieres annees
            self.year_filter.addItem(str(y), ("year", y))
        for label, a, b in (("2020s", 2020, 2030), ("2010s", 2010, 2020),
                            ("2000s", 2000, 2010), ("1990s", 1990, 2000)):
            self.year_filter.addItem(label, ("range", a, b))
        self.year_filter.addItem(tr("anime.filter.year.before1990"), ("range", 0, 1990))
        self.year_filter.currentIndexChanged.connect(self.reload)
        fbar.addWidget(filter_pair(tr("anime.filter.year"), self.year_filter))
        # debounce 400 ms sur le champ tag : 1 requete AniList par frappe sinon (rate-limit)
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(400)
        self._filter_timer.timeout.connect(self.reload)
        self.rating_filter = QComboBox()
        self.rating_filter.addItem(tr("anime.filter.all"), None)
        for note in RATING_MIN[1:]:
            self.rating_filter.addItem(f"≥ {note:g}", note)
        self.rating_filter.currentIndexChanged.connect(self.reload)
        fbar.addWidget(filter_pair(tr("anime.filter.rating"), self.rating_filter))
        fbar.addWidget(filter_pair(tr("anime.filter.sort"), self.sort_filter))
        self.advanced_btn = QPushButton(tr("anime.filter.advanced"))
        self.advanced_btn.setObjectName("secondary")
        self.advanced_btn.setCheckable(True)
        self.advanced_btn.toggled.connect(self._toggle_advanced)
        fbar.addWidget(self.advanced_btn)
        fbar.addStretch(1)
        dlay.addLayout(fbar)

        # --- panneau avance (repliable) ---
        self.advanced_panel = QWidget()
        abar = FlowLayout(self.advanced_panel)
        abar.setContentsMargins(0, 0, 0, 0)
        abar.setSpacing(8)
        self.genre_picker = GenrePicker("anime.filter.genre",
                                        [("anime.filter.genre.mode.include", "in"),
                                         ("anime.filter.genre.mode.exclude", "not")])
        self.genre_picker.changed.connect(self.reload)
        abar.addWidget(self.genre_picker)
        self.source_filter = QComboBox()
        for v in SOURCES:
            self.source_filter.addItem(tr("anime.filter.all") if v is None else v, v)
        self.source_filter.currentIndexChanged.connect(self.reload)
        abar.addWidget(filter_pair(tr("anime.filter.source"), self.source_filter))
        self.country_filter = QComboBox()
        for v in COUNTRIES:
            self.country_filter.addItem(tr("anime.filter.all") if v is None else v, v)
        self.country_filter.currentIndexChanged.connect(self.reload)
        abar.addWidget(filter_pair(tr("anime.filter.country"), self.country_filter))

        self.language_filter = QComboBox()
        for v in LANGUAGES:
            self.language_filter.addItem(tr("anime.filter.language.all") if v is None else tr("anime.filter.language.ja"), v)
        self.language_filter.currentIndexChanged.connect(self.reload)
        abar.addWidget(filter_pair(tr("anime.filter.language"), self.language_filter))

        self.tag_filter = QLineEdit()
        self.tag_filter.setPlaceholderText(tr("anime.filter.tag.placeholder"))
        self.tag_filter.setMaximumWidth(140)
        self.tag_filter.textChanged.connect(lambda _=None: self._filter_timer.start())
        abar.addWidget(filter_pair(tr("anime.filter.tag"), self.tag_filter))
        self.duration_filter = QSpinBox()
        self.duration_filter.setRange(0, 1000)
        self.duration_filter.setSpecialValueText(tr("anime.filter.all"))
        self.duration_filter.valueChanged.connect(self.reload)
        abar.addWidget(filter_pair(tr("anime.filter.duration"), self.duration_filter))
        self.episodes_filter = QSpinBox()
        self.episodes_filter.setRange(0, 2000)
        self.episodes_filter.setSpecialValueText(tr("anime.filter.all"))
        self.episodes_filter.valueChanged.connect(self.reload)
        abar.addWidget(filter_pair(tr("anime.filter.episodes"), self.episodes_filter))
        self.adult_check = QCheckBox(tr("anime.filter.adult"))
        self.adult_check.toggled.connect(self.reload)
        abar.addWidget(self.adult_check)
        abar.addStretch(1)
        self.advanced_panel.setVisible(False)
        dlay.addWidget(self.advanced_panel)
        # alignement de la colonne filtres : labels à largeur uniforme, contrôles en stretch
        pairs = [pr for pr in din.findChildren(QWidget, "filterPair")
                 if not self.advanced_panel.isAncestorOf(pr)]
        labs = [pr.findChild(QLabel, "filterLabel") for pr in pairs]
        labs = [l for l in labs if l is not None]
        lab_w = max([l.sizeHint().width() for l in labs] + [110])
        for pair in pairs:
            lab = pair.findChild(QLabel, "filterLabel")
            ctrls = [w for w in pair.findChildren(QWidget, "", Qt.FindDirectChildrenOnly) if w is not lab]
            if lab is None or len(ctrls) != 1:
                continue
            lab.setMinimumWidth(lab_w)
            lab.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
            ctrls[0].setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            pair.layout().setStretch(1, 1)
            pair.layout().setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        dlay.addStretch(1)
        dscroll.setWidget(din)
        dl = QVBoxLayout(self.drawer)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(dscroll)
        # pas de QGraphicsDropShadowEffect ici : sur un enfant positionné
        # manuellement (hors layout), l'effet empeche le widget d'etre peint.

        self.grid = CardGrid()
        self.grid.setObjectName("cardGrid")
        self.grid.set_card_icon_fn(self._card_icon)  # hover : overlay + meta (2026-12-13)
        self.grid.set_grid_mode(True)  # grille pleine largeur, colonnes explicites (2026-12-14)
        self.grid.card_size_changed.connect(self._refit_cards)
        self.grid.clicked.connect(self._on_open)
        self.grid.itemActivated.connect(self._on_open)  # Entrée clavier
        layout.addWidget(self.grid, 1)
        # skeletons shimmer pendant le chargement (meme pattern que search_tab)
        from .skeleton import SkeletonGrid
        self.skeletons = SkeletonGrid(self.grid, rows=2)  # épouse la grille réelle (colonnes + taille)
        self.skeletons.setVisible(False)
        layout.addWidget(self.skeletons)

        # pagination compacte dans la barre du haut, à droite (2026-12-13) :
        # chevrons seuls (tooltips conservés) + label "1 / 3" ; la ligne du bas disparaît
        from . import icons as ui_icons
        from .empty_state import ICON_COLOR

        self.prev_btn = QPushButton()
        self.prev_btn.setObjectName("secondary")
        self.prev_btn.setIcon(ui_icons.icon("chevron-left", 14, ICON_COLOR))
        self.prev_btn.setToolTip(tr("pager.prev"))
        self.prev_btn.setAccessibleName(tr("pager.prev"))
        self.next_btn = QPushButton()
        self.next_btn.setObjectName("secondary")
        self.next_btn.setIcon(ui_icons.icon("chevron-right", 14, ICON_COLOR))
        self.next_btn.setToolTip(tr("pager.next"))
        self.next_btn.setAccessibleName(tr("pager.next"))
        self.page_label = QLabel("")
        self.page_label.setObjectName("subtitle")
        self.prev_btn.clicked.connect(self._prev_page)
        self.next_btn.clicked.connect(self._next_page)
        bar.addWidget(self.prev_btn)
        bar.addWidget(self.page_label)
        bar.addWidget(self.next_btn)

        self._genre_worker: _FetchWorker | None = None
        # la liste par defaut (tmdb_recent) a un preset de tri : synchronise la combo
        # tri et l'etat des filtres AVANT le 1er chargement (defaut TMDB, pas AniList)
        _key, _src, _preset = self._current_list()
        self._repopulate_sort(_src)
        _psort = (_preset.get("params") or {}).get("sort")
        if _src == "tmdb" and _psort:
            _i = self.sort_filter.findData(_psort)
            if _i >= 0:
                self.sort_filter.blockSignals(True)
                self.sort_filter.setCurrentIndex(_i)
                self.sort_filter.blockSignals(False)
        self._update_source_ui()
        self.reload()
        self._start_genres()
        self.ensure_discover_caps()  # le daemon démarre APRÈS la MainWindow : le 1er fetch peut échouer

    def _start_genres(self) -> None:
        """Charge la liste des genres en arrière-plan selon la source : AniList
        (genre_collection, noms) ou TMDB (client.genres(kind), id+name)."""
        from .workers import bind_worker

        source = self._current_list()[1]
        if source == "tmdb" and self._tmdb_discover:
            kind = self._current_list()[2].get("kind", "shows")
            fn = lambda: self.client.genres(kind)
        else:
            fn = lambda: genre_collection()
        worker = _FetchWorker(fn)
        worker.done.connect(self._on_genres)
        worker.failed.connect(lambda msg: None)  # sans genres, le filtre reste sur 'Tous'
        bind_worker(self, "_genre_worker", worker)  # ref gardée jusqu'au 'finished' réel
        worker.start()

    def _on_genres(self, genres: list) -> None:
        tmdb = self._current_list()[1] == "tmdb" and self._tmdb_discover
        items = []
        for g in genres:
            if tmdb and isinstance(g, dict):
                items.append((str(g.get("name") or g.get("id")), g.get("id")))
            else:
                items.append((str(g), str(g)))
        self.genre_picker.set_genres(items)


    # --- source TMDB (patch daemon 0004) : listes « TMDB · … », séparées d'AniList ---

    def _current_list(self) -> tuple:
        """Entrée (clé i18n, source, preset) actuellement sélectionnée dans la combo."""
        return LISTS[self.list_filter.currentIndex()]

    def _start_discover_caps(self) -> None:
        """Détecte en arrière-plan si le daemon supporte with_keywords/air_date (patch 0004)."""
        from .workers import bind_worker

        worker = _FetchWorker(lambda: self.client.discover_params())
        worker.done.connect(self._on_discover_caps)
        worker.failed.connect(lambda msg: self._on_discover_caps({}))  # daemon ancien/indispo
        bind_worker(self, "_caps_worker", worker)
        worker.start()

    def ensure_discover_caps(self) -> None:
        """Retente /api/discover/params si les caps n'ont jamais été reçues OK (le 1er
        fetch au __init__ a pu échouer : le daemon démarre APRÈS la MainWindow) ou si le
        daemon a été redémarré/mis à jour depuis. Idempotent : worker en cours ou caps
        déjà OK -> no-op."""
        wk = getattr(self, "_caps_worker", None)
        if wk is not None and wk.isRunning():
            return
        if self._caps_received and self._tmdb_discover:
            return
        self._start_discover_caps()

    def _on_discover_caps(self, params: dict) -> None:
        self._caps_received = True
        shows = params.get("shows") or []
        self._tmdb_discover = "with_keywords" in shows and "air_date.gte" in shows
        self._anime_pool_ok = "anime_pool" in shows  # patch 0006+ (constat #13)
        sorts = params.get("sort_by") or {}
        self._tmdb_last_air = "last_air_date.desc" in (sorts.get("shows") or [])
        if self._current_list()[1] == "tmdb":
            self._repopulate_sort("tmdb")  # retire « Dernier épisode » si daemon < 0005
        self._apply_tmdb_availability()
        if self._list_fallback_active and self._tmdb_discover:
            # caps arrivées APRÈS le fallback auto (daemon démarrait au lancement) :
            # on revient à la liste par défaut tmdb_recent, l'utilisateur n'a rien choisi
            self._list_fallback_active = False
            self.list_filter.blockSignals(True)
            self.list_filter.setCurrentIndex(0)
            self.list_filter.blockSignals(False)
            self._on_list_changed(0)  # tri preset + filtres + reload, comme un vrai choix
            return
        self._update_source_ui()

    def _first_enabled_list_index(self) -> int:
        """Index de la 1re entrée activée de la combo liste (fallback daemon ancien :
        l'index 0 peut être une entrée TMDB grisée)."""
        model = self.list_filter.model()
        for i in range(self.list_filter.count()):
            item = model.item(i)
            if item is not None and item.flags() & Qt.ItemFlag.ItemIsEnabled:
                return i
        return 0

    def _apply_tmdb_availability(self) -> None:
        """Grise (ou réactive) les entrées TMDB de la combo selon le support daemon. Si l'entrée
        active est TMDB et non supportée, on retombe sur la 1re entrée activée (AniList)."""
        model = self.list_filter.model()
        for i, (_key, source, _preset) in enumerate(LISTS):
            if source != "tmdb":
                continue
            item = model.item(i)
            if item is None:
                continue
            flags = item.flags()
            if self._tmdb_discover:
                flags |= Qt.ItemFlag.ItemIsEnabled
                item.setToolTip("")
            else:
                flags &= ~Qt.ItemFlag.ItemIsEnabled
                item.setToolTip(tr("anime.tmdb.unavailable"))
            item.setFlags(flags)
        if LISTS[self.list_filter.currentIndex()][1] == "tmdb" and not self._tmdb_discover:
            self._list_fallback_active = True  # fallback auto : restaurable quand les caps arrivent
            self.list_filter.blockSignals(True)
            self.list_filter.setCurrentIndex(self._first_enabled_list_index())
            self.list_filter.blockSignals(False)
            self._start_genres()  # genres de la source de repli (AniList), comme _on_list_changed
            self.reload()

    def _tmdb_on_widgets(self) -> list:
        """Filtres communs, actifs en source TMDB ET AniList (année/note/tri/genre/pays)."""
        return [self.year_filter, self.rating_filter, self.sort_filter, self.genre_picker,
                self.country_filter, self.filters_btn, self.advanced_btn]

    def _tmdb_off_widgets(self) -> list:
        """Contrôles grisés en source TMDB : pas d'équivalent discover (la route search
        texte est en conflit /:tmdbId -> 400, mesuré)."""
        return [self.search_edit, self.format_filter, self.status_filter, self.source_filter,
                self.tag_filter, self.duration_filter, self.episodes_filter, self.adult_check]

    def _update_source_ui(self) -> None:
        """A1 + filtres TMDB : les filtres communs restent actifs dans les deux sources ;
        en TMDB, la langue est active et la recherche/format/statut/source/tag/durée/
        épisodes/adulte sont grisés (pas d'équivalent discover) ; en AniList tout est actif."""
        tmdb = self._current_list()[1] == "tmdb" and self._tmdb_discover
        for w in self._tmdb_on_widgets():
            w.setEnabled(True)
        self.language_filter.setEnabled(tmdb)  # with_original_language : TMDB only
        for w in self._tmdb_off_widgets():
            w.setEnabled(not tmdb)
        self.search_edit.setToolTip(tr("anime.tmdb.search.unavailable") if tmdb else "")
        if tmdb and self.genre_picker.mode() == "in":
            self.genre_picker.setToolTip(tr("anime.tmdb.genre.in.tooltip"))
        else:
            self.genre_picker.setToolTip("")

    def set_origins(self, origins) -> None:
        """Origines d'animation du pool TMDB (settings.anime_tmdb_origins, patch daemon 0006).
        Recharge la liste courante si la valeur a changé."""
        codes = [str(o).upper() for o in (origins or []) if o]
        if codes == self._origins:
            return
        self._origins = codes
        self.reload()

    def _tmdb_request(self) -> tuple:
        """(kind, params discover) de l'entrée TMDB sélectionnée. last_air_date.* (patch
        0005) retombe sur popularity.desc si le daemon ne le whiteliste pas."""
        _key, _source, preset = self._current_list()
        # daemon sans anime_pool (patch 0006 absent) : on ne lui envoie pas le param
        # silencieusement ignoré — on retombe sur le pool keyword seul, averti (constat #13)
        origins = self._origins if self._anime_pool_ok else []
        if self._origins and not self._anime_pool_ok:
            log.warning("daemon sans anime_pool : origines %s ignorées (pool keyword seul)", self._origins)
        params = anime_tmdb_params(origins=origins, **preset.get("params", {}))
        if not self._tmdb_last_air:
            params["sort_by"] = _fallback_tmdb_sort(params.get("sort_by"))
        return preset.get("kind", "shows"), params

    def _tmdb_effective_request(self) -> tuple:
        """(kind, params) effectifs de la liste TMDB courante : preset + filtres UI fusionnés
        (les filtres priment, ex. sort_by). Utilisé par reload() ET _next_page() : toutes les
        pages partent avec les MÊMES params (seul `page` change) — sinon une page 2 fetchée
        sans les filtres UI actifs produirait une pagination incohérente (2026-12-14)."""
        kind, params = self._tmdb_request()
        return kind, {**params, **self._tmdb_collect_filters()}

    def _tmdb_page(self, kind: str, params: dict, page: int) -> tuple:
        """Une page discover TMDB -> (items, has_more, total) dans le format d'_on_loaded."""
        mp = self.client.discover_page(kind, params, page=page, limit=PAGE_SIZE)
        return list(mp.items), int(mp.page) < int(mp.total_pages), int(mp.total_results)

    def _set_checked_genres(self, names: list, exclude: bool = False) -> None:
        """Coche les genres du picker (créés à la volée si absents, comme avant),
        pose le mode in/excl, puis recharge."""
        self.genre_picker.set_mode("not" if exclude else "in")
        current = {v for _b, v, _l in self.genre_picker._chips}
        items = self.genre_picker.genres()
        for n in names:
            if n not in current:
                items.append((str(n), n))
        if len(items) != len(self.genre_picker._chips):
            self.genre_picker.set_genres(items)
        self.genre_picker.set_checked(list(names))
        self.reload()

    def stop(self) -> None:
        """Annule coopérativement les workers en cours (jamais terminate() :
        un QThread détruit en vol fait avorter le process)."""
        from .workers import cancel_worker

        graveyard = getattr(self, "_graveyard", None)
        if graveyard is None:
            graveyard = self._graveyard = []
        for attr in ("_worker", "_genre_worker", "_caps_worker"):
            worker = getattr(self, attr, None)
            setattr(self, attr, None)
            cancel_worker(worker, graveyard)

    def _collect_filters(self) -> dict:
        """Filtres actifs -> args GraphQL de Page.media (voir MEDIA_FILTER_ARGS)."""
        filters = {
            "format": self.format_filter.currentData(),
            "status": self.status_filter.currentData(),
            "source": self.source_filter.currentData(),
            "countryOfOrigin": self.country_filter.currentData(),
            "tag": self.tag_filter.text().strip() or None,
            "duration_greater": self.duration_filter.value() or None,
            "episodes_greater": self.episodes_filter.value() or None,
            "isAdult": True if self.adult_check.isChecked() else False,
        }
        ydata = self.year_filter.currentData()  # ("year", y) ou ("range", a, b) ; QVariant -> list
        if isinstance(ydata, (list, tuple)) and len(ydata) == 2 and ydata[0] == "year":
            filters["seasonYear"] = int(ydata[1])
        elif isinstance(ydata, (list, tuple)) and len(ydata) == 3 and ydata[0] == "range":
            a, b = int(ydata[1]), int(ydata[2])  # decennie / "avant 1990" -> plage startDate (FuzzyDateInt)
            if a > 0:
                filters["startDate_greater"] = a * 10000
            filters["startDate_lesser"] = b * 10000
        checked = [lbl for lbl, _v in self.genre_picker.checked_items()]
        if checked:  # multi-genres : genre_in (AND) ou genre_not_in selon le mode
            filters["genre_not_in" if self.genre_picker.mode() == "not" else "genre_in"] = checked
        rating = self.rating_filter.currentData()
        if rating:
            filters["averageScore_greater"] = int(float(rating) * 10)  # AniList: score sur 0-100
        return {k: v for k, v in filters.items() if v is not None}

    def _tmdb_collect_filters(self) -> dict:
        """Filtres UI actifs -> params /api/{kind}/discover (whitelist daemon 0003+0004,
        mesuré en live). Le genre 16 (Animation) de base vient du preset ; en mode 'in'
        on fait un AND explicite avec."""
        params: dict = {}
        ydata = self.year_filter.currentData()
        if isinstance(ydata, (list, tuple)) and len(ydata) == 2 and ydata[0] == "year":
            params["date.gte"] = params["date.lte"] = str(int(ydata[1]))
        elif isinstance(ydata, (list, tuple)) and len(ydata) == 3 and ydata[0] == "range":
            a, b = int(ydata[1]), int(ydata[2])
            if a > 0:
                params["date.gte"] = str(a)
            params["date.lte"] = str(b)
        note = self.rating_filter.currentData()
        if note:
            params["vote_average.gte"] = str(note)
        sort = self.sort_filter.currentData()
        if sort:
            params["sort_by"] = str(sort) if self._tmdb_last_air else _fallback_tmdb_sort(sort)
        ids = self.genre_picker.checked()
        if ids:
            if self.genre_picker.mode() == "not":
                params["without_genres"] = ",".join(str(v) for v in ids)
            else:
                params["with_genres"] = "16," + ",".join(str(v) for v in ids)  # AND avec Animation
        country = self.country_filter.currentData()
        if country:
            params["with_origin_country"] = str(country)
        lang = self.language_filter.currentData()
        if lang:
            params["with_original_language"] = str(lang)
        return params

    def _toggle_drawer(self, checked: bool) -> None:
        """Bouton « Filtres » : ouvre/ferme le volet latéral (en surimpression, animé en slide)."""
        from . import motion

        if checked:
            self._position_drawer()
            target = self.drawer.geometry()
            self.drawer.setVisible(True)
            self.drawer.raise_()
            motion.slide_in(self.drawer, target, from_dx=24, keep=self._drawer_anims)
        else:
            target = self.drawer.geometry()
            motion.slide_out(self.drawer, target.x() + 24,
                             on_done=lambda: self.drawer.setVisible(False), keep=self._drawer_anims)

    def _position_drawer(self) -> None:
        """Volet en overlay à droite, sur la hauteur de la zone contenu (la grille ne bouge pas)."""
        area = self.grid.geometry()  # coordonnées relatives au widget (layout racine)
        self.drawer.setGeometry(
            self.width() - self.drawer.width() - 12,
            area.y(),
            self.drawer.width(),
            max(area.height(), self.drawer.sizeHint().height()),
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.drawer.isVisible():
            self._position_drawer()

    def _toggle_advanced(self, checked: bool) -> None:
        self.advanced_panel.setVisible(checked)

    def _reset_genres(self) -> None:
        """Décoche tous les genres du picker puis recharge (filtre serveur)."""
        self.genre_picker.set_checked([])
        self.reload()

    def _reset_tag(self) -> None:
        """Vide le champ tag (sans attendre le debounce) puis recharge.

        setText AVANT le stop() : textChanged re-arme le timer de debounce,
        le stop() juste apres l'annule -> un seul reload, pas de 2e appel serveur.
        """
        self.tag_filter.setText("")
        self._filter_timer.stop()
        self.reload()

    def _update_chips(self) -> None:
        """Chips des filtres actifs : un chip par filtre non par défaut. Tous les
        filtres anime partent côté serveur : le reset remet le widget à défaut et
        le signal connecté appelle reload(). En source TMDB : aucun filtre AniList actif."""
        if self._current_list()[1] == "tmdb":
            # chips des filtres TMDB actifs (année/note/tri/genre/pays/langue)
            chips = []
            if self.year_filter.currentData() is not None:
                chips.append(("year", f"{tr('anime.filter.year')} {self.year_filter.currentText()}",
                              lambda: self.year_filter.setCurrentIndex(0)))
            if self.rating_filter.currentData() is not None:
                chips.append(("rating", f"{tr('anime.filter.rating')} {self.rating_filter.currentText()}",
                              lambda: self.rating_filter.setCurrentIndex(0)))
            _key, _src, kwargs = LISTS[self.list_filter.currentIndex()]
            preset_sort = (kwargs.get("params") or {}).get("sort")
            if preset_sort and self.sort_filter.currentData() != preset_sort:
                idx = self.sort_filter.findData(preset_sort)
                chips.append(("sort", f"{tr('anime.filter.sort')} {self.sort_filter.currentText()}",
                              lambda: self.sort_filter.setCurrentIndex(idx if idx >= 0 else 0)))
            checked = [lbl for lbl, _v in self.genre_picker.checked_items()]
            if checked:
                label = f"{tr('anime.filter.genre')} {', '.join(checked)}"
                if self.genre_picker.mode() == "not":
                    label += f" ({tr('anime.filter.genre.mode.exclude')})"
                chips.append(("genres", label, self._reset_genres))
            if self.country_filter.currentData() is not None:
                chips.append(("country", f"{tr('anime.filter.country')} {self.country_filter.currentText()}",
                              lambda: self.country_filter.setCurrentIndex(0)))
            if self.language_filter.currentData() is not None:
                chips.append(("language", f"{tr('anime.filter.language')} {self.language_filter.currentText()}",
                              lambda: self.language_filter.setCurrentIndex(0)))
            self.chips.set_chips(chips)
            self.filters_btn.setText(tr("catalog.filters") + (f" ({len(chips)})" if chips else ""))
            return
        chips = []
        if self.format_filter.currentData() is not None:
            chips.append(("format", f"{tr('anime.filter.format')} {self.format_filter.currentText()}",
                          lambda: self.format_filter.setCurrentIndex(0)))
        if self.status_filter.currentData() is not None:
            chips.append(("status", f"{tr('anime.filter.status')} {self.status_filter.currentText()}",
                          lambda: self.status_filter.setCurrentIndex(0)))
        if self.year_filter.currentData() is not None:
            chips.append(("year", f"{tr('anime.filter.year')} {self.year_filter.currentText()}",
                          lambda: self.year_filter.setCurrentIndex(0)))
        if self.rating_filter.currentData() is not None:
            chips.append(("rating", f"{tr('anime.filter.rating')} {self.rating_filter.currentText()}",
                          lambda: self.rating_filter.setCurrentIndex(0)))
        # tri : chip seulement si la combo diffère du preset de la liste choisie
        _, _, kwargs = LISTS[self.list_filter.currentIndex()]
        preset_sort = kwargs.get("sort")
        if preset_sort and self.sort_filter.currentData() != preset_sort:
            idx = self.sort_filter.findData(preset_sort)
            chips.append(("sort", f"{tr('anime.filter.sort')} {self.sort_filter.currentText()}",
                          lambda: self.sort_filter.setCurrentIndex(idx if idx >= 0 else 0)))
        checked = [lbl for lbl, _v in self.genre_picker.checked_items()]
        if checked:
            label = f"{tr('anime.filter.genre')} {', '.join(checked)}"
            if self.genre_picker.mode() == "not":
                label += f" ({tr('anime.filter.genre.mode.exclude')})"
            chips.append(("genres", label, self._reset_genres))
        if self.source_filter.currentData() is not None:
            chips.append(("source", f"{tr('anime.filter.source')} {self.source_filter.currentText()}",
                          lambda: self.source_filter.setCurrentIndex(0)))
        if self.country_filter.currentData() is not None:
            chips.append(("country", f"{tr('anime.filter.country')} {self.country_filter.currentText()}",
                          lambda: self.country_filter.setCurrentIndex(0)))
        tag = self.tag_filter.text().strip()
        if tag:
            chips.append(("tag", f"{tr('anime.filter.tag')} {tag}", self._reset_tag))
        if self.duration_filter.value():
            chips.append(("duration", f"{tr('anime.filter.duration')} {self.duration_filter.value()}",
                          lambda: self.duration_filter.setValue(0)))
        if self.episodes_filter.value():
            chips.append(("episodes", f"{tr('anime.filter.episodes')} {self.episodes_filter.value()}",
                          lambda: self.episodes_filter.setValue(0)))
        if self.adult_check.isChecked():
            chips.append(("adult", tr("anime.filter.adult"),
                          lambda: self.adult_check.setChecked(False)))
        self.chips.set_chips(chips)
        # badge du bouton « Filtres » : nombre de filtres actifs
        self.filters_btn.setText(tr("catalog.filters") + (f" ({len(chips)})" if chips else ""))

    def _on_list_changed(self, idx: int) -> None:
        """A5 : le preset de tri de la liste choisie synchronise la combo tri (AniList et
        TMDB). Changement de source -> filtres AniList grisés/actifs, puis reload."""
        _key, source, kwargs = LISTS[idx]
        self._list_fallback_active = False  # choix utilisateur explicite : plus de restauration auto
        if source == "tmdb" and not self._tmdb_discover:
            # entrée TMDB forcée alors que le daemon est trop ancien : retour 1re entrée activée (AniList)
            self.list_filter.blockSignals(True)
            self.list_filter.setCurrentIndex(self._first_enabled_list_index())
            self.list_filter.blockSignals(False)
            return
        self._repopulate_sort(source)  # d'abord : la combo doit contenir les bons sorts
        if source == "anilist":
            sort = kwargs.get("sort")
            if sort:
                i = self.sort_filter.findData(sort)
                if i >= 0:
                    self.sort_filter.blockSignals(True)
                    self.sort_filter.setCurrentIndex(i)
                    self.sort_filter.blockSignals(False)
        elif source == "tmdb":
            preset_sort = (kwargs.get("params") or {}).get("sort")
            if preset_sort:
                i = self.sort_filter.findData(preset_sort)
                if i >= 0:
                    self.sort_filter.blockSignals(True)
                    self.sort_filter.setCurrentIndex(i)
                    self.sort_filter.blockSignals(False)
        self._update_source_ui()
        self._start_genres()  # genres selon la source (AniList noms / TMDB ids)
        self.reload()

    def _repopulate_sort(self, source: str) -> None:
        """Repeuple la combo tri selon la source : SORTS_TMDB (sort_by daemon) en TMDB,
        SORTS (enums AniList) sinon. La sélection courante est conservée si elle existe des deux côtés."""
        sorts = SORTS_TMDB if source == "tmdb" else SORTS
        if source == "tmdb" and not self._tmdb_last_air:
            sorts = [(k, v) for k, v in sorts if not str(v).startswith("last_air_date.")]
        current = self.sort_filter.currentData()
        self.sort_filter.blockSignals(True)
        self.sort_filter.clear()
        for key, val in sorts:
            self.sort_filter.addItem(tr(key), val)
        idx = self.sort_filter.findData(current)
        self.sort_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self.sort_filter.blockSignals(False)

    def _request_args(self) -> tuple:
        """(sort, search, filters) courants : preset de liste + filtres UI (source AniList)."""
        _, _, kwargs = LISTS[self.list_filter.currentIndex()]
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
        return sort, search, filters

    def reload(self) -> None:
        if self._worker is not None:
            self._release_worker()  # en cours -> annulé ; fini mais signal pas traité -> libéré ; on relance dans les deux cas
        self.page = 0
        self._anilist_page = 1  # on repart de la page 1 AniList (per_page = PAGE_SIZE)
        self._tmdb_page_num = 1  # idem pour la pagination discover TMDB
        self.grid.clear()  # m17 : pas d'ancienne grille pendant le chargement
        self._thumb_items.clear()
        self.count_label.setText(tr("anime.loading"))
        self.skeletons.setVisible(True)  # skeletons tant que pas charge
        self._update_chips()  # les chips reflètent les filtres dès le changement (avant le retour serveur)
        _key, source, _preset = self._current_list()
        if source == "tmdb" and self._tmdb_discover:
            kind, params = self._tmdb_effective_request()
            self._start(lambda: (True,) + self._tmdb_page(kind, params, 1))
        else:
            sort, search, filters = self._request_args()
            self._start(lambda: (True,) + self._fetch_anilist_page(search, 1, PAGE_SIZE, sort, filters))

    def _on_search(self) -> None:
        self.reload()  # la recherche texte passe aussi par browse_anime (search + filtres)

    def _fetch_anilist_page(self, search: str, page: int, per_page: int, sort, filters: dict) -> tuple:
        """Page AniList + pré-résolution TMDB des entrées DANS LE WORKER : resolve()
        fait du réseau (jusqu'à 2 recherches daemon par anime) et ne doit jamais
        tourner dans le thread GUI (constat #7 — _render_page n'appelle plus resolve
        que sur le cache disque, donc instantané)."""
        entries, has_more, total = browse_anime_page(search=search, page=page, per_page=per_page,
                                                      sort=sort, filters=filters)
        for e in entries:
            self.resolver.resolve(e)
        return entries, has_more, total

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

    def _on_loaded(self, result) -> None:
        self._release_worker()
        if isinstance(result, tuple) and len(result) == 4:
            first, entries, has_more, total = result
        else:  # appel direct (tests) avec une liste seule -> remplace
            entries, first = result, True
            has_more, total = getattr(self, "_has_more", False), len(result)
        if first:
            self.entries = list(entries)
            self.page = 0
        else:  # page suivante (AniList ou discover TMDB) : on append ET on affiche la nouvelle page
            self.entries.extend(entries)
            self._anilist_page = self._pending_page
            self._tmdb_page_num = self._pending_page
            self.page += 1  # un seul clic sur › doit montrer la page fetchée (sinon 2 clics)
        self._has_more = bool(has_more)
        self._total = total
        self._render_page()

    def _on_failed(self, message: str) -> None:
        self._release_worker()
        self.entries = []
        self.count_label.setText(tr("anime.error").format(exc=message))
        self.retry_btn.setVisible(True)  # proposer de reessayer
        self._render_page()

    def _card_icon(self, item, hover: bool = False) -> None:
        """Icône de la card (repos ou hover) : poster + année + overlay/meta au hover.
        Sert au rendu initial, à l'arrivée des vignettes, au rethème et au survol."""
        r = item.data(Qt.ItemDataRole.UserRole)
        if r is None:
            return
        pix = self.loader.get(r.title) or placeholder_pixmap(r.title, theme=self._theme)
        item.setIcon(compose_card(pix, r.title, r.quality or "", year=year_of(r) or None,
                                  theme=self._theme, hover=hover, meta=card_meta(r)))

    def _render_page(self) -> None:
        self.skeletons.setVisible(False)  # resultats recus/erreur -> plus de skeletons
        items = self.entries
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.page = min(self.page, pages - 1)
        self.grid.clear()
        self._thumb_items.clear()
        for e in items[self.page * PAGE_SIZE:(self.page + 1) * PAGE_SIZE]:
            if isinstance(e, TorrentResult):
                # source TMDB : l'item du daemon est déjà un TorrentResult (tmdb_id en extra),
                # aucune résolution par titre (pas d'appel réseau TmdbResolver.resolve)
                r = e
                cover = ""
                if isinstance(r.extra, dict):
                    cover = r.extra.get("poster") or r.extra.get("image") or r.extra.get("backdrop") or ""
            else:
                # source AniList : résolution du tmdb_id par titre (cache disque)
                tmdb_id = self.resolver.resolve(e)
                r = anime_to_result(e, tmdb_id)
                cover = e.cover
            item = CardItem()
            item.setSizeHint(self.grid.card_size() + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip(r.title)
            self.grid.addItem(item)
            self._thumb_items[r.title] = item
            self._card_icon(item)
            if cover:
                self.loader.request(r.title, cover, r.title)
        self.page_label.setText(tr("pager.page_short").format(cur=self.page + 1, total=pages))
        self.prev_btn.setEnabled(self.page > 0)
        self.next_btn.setEnabled(self.page < pages - 1 or self._has_more)  # hasNextPage AniList
        count = tr("anime.count").format(n=len(items))
        if self._total > len(items):
            count = f"{count} / {self._total}"
        self.count_label.setText(count)
        self._update_chips()  # chips des filtres actifs, au même endroit que count_label

    def _prev_page(self) -> None:
        if self.page > 0:
            self.page -= 1
            self._render_page()

    def _next_page(self) -> None:
        pages = max(1, (len(self.entries) + PAGE_SIZE - 1) // PAGE_SIZE)
        if self.page < pages - 1:
            self.page += 1
            self._render_page()
            return
        # page client pleine : si la source a une suite, la chercher (vraie pagination serveur)
        if not self._has_more or (self._worker is not None and self._worker.isRunning()):
            return
        self._pending_page = self._anilist_page + 1
        page = self._pending_page
        _key, source, _preset = self._current_list()
        if source == "tmdb" and self._tmdb_discover:
            self._pending_page = self._tmdb_page_num + 1
            kind, params = self._tmdb_effective_request()  # mêmes params que la page 1 (filtres UI inclus)
            self._start(lambda: (False,) + self._tmdb_page(kind, params, self._pending_page))
            return
        sort, search, filters = self._request_args()
        self._start(lambda: (False,) + self._fetch_anilist_page(search, page, PAGE_SIZE, sort, filters))

    def _claim_open(self, key: str, delay: float = 0.5) -> bool:
        """Debounce : un double-clic émet 2-3 signaux (clicked x2 + activated) -> 1 ouverture."""
        now = time.monotonic()
        if now - self._last_open.get(key, 0.0) < delay:
            return False
        self._last_open[key] = now
        return True

    def _on_open(self) -> None:
        item = self.grid.currentItem()
        if item is None:
            return
        # débounce PAR CARTE : un double-clic n'ouvre qu'une fois, mais deux cartes
        # différentes restent ouvrables à moins de 500 ms d'intervalle
        if not self._claim_open(f"grid:{id(item)}"):
            return
        result = item.data(Qt.ItemDataRole.UserRole)
        if result is not None:
            self.open_media.emit(result)

    def set_theme(self, theme: str) -> None:
        """Propagates the theme to thumbnails/cards (F12: contrast in light theme)."""
        self._theme = theme
        self.loader.set_theme(theme)
        self._retheme_cards()  # u12 : recompose les cartes existantes avec le nouveau thème

    def _retheme_cards(self) -> None:
        """u12 : recompose l'icône de chaque carte affichée avec self._theme (via _card_icon)."""
        for item in list(self._thumb_items.values()):
            self._card_icon(item)

    def _refit_cards(self, size: QSize) -> None:
        """Cards dynamiques (2026-12-13) : nouvelle taille -> sizeHint + recomposition de chaque carte."""
        hint = size + QSize(4, 4)
        for item in list(self._thumb_items.values()):
            item.setSizeHint(hint)
            self._card_icon(item)

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        item = self._thumb_items.get(key)
        if item is not None:
            self._card_icon(item)
