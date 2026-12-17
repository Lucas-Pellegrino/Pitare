"""Onglet Catalogue : listes TMDB officielles en grille de cartes (gauche) +
page detail plein ecran MediaDetailPage pour la navigation fiche -> saisons -> episodes -> streams."""

from __future__ import annotations

import time

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import default_config_dir
from ..daemon.client import DaemonError, ElementumClient, TorrentResult
from ..i18n import tr, tr_plural
from .card_grid import CardGrid, CardItem
from .filter_chips import FilterChips, filter_pair
from .genre_picker import GenrePicker
from .flow_layout import FlowLayout
from .thumbnails import CARD_SIZE, ThumbnailLoader, card_flags, card_meta, compose_card, placeholder_pixmap, year_of

# Listes TMDB par onglet : "movies" (Films) et "shows" (Séries / TV) — le daemon
# ne connaît que ces deux kinds (api/movies/lists, api/shows/lists).
LISTS_BY_KIND = {
    "movies": [
        ("catalog.list.movies.now_playing", "now_playing"),  # defaut : sorties recentes
        ("catalog.list.movies.popular", "popular"),
        ("catalog.list.movies.trending", "trending"),
        ("catalog.list.movies.top_rated", "top_rated"),
        ("catalog.list.movies.upcoming", "upcoming"),
        ("catalog.list.movies.trakt_trending", "trakt:trending"),
        ("catalog.list.movies.trakt_anticipated", "trakt:anticipated"),
        ("catalog.list.by_genre", "by_genre"),  # filtrage serveur explicite (il faut un genre)
    ],
    "shows": [
        ("catalog.list.shows.on_the_air", "on_the_air"),  # defaut : sorties recentes
        ("catalog.list.shows.popular", "popular"),
        ("catalog.list.shows.trending", "trending"),
        ("catalog.list.shows.top_rated", "top_rated"),
        ("catalog.list.shows.trakt_trending", "trakt:trending"),
        ("catalog.list.shows.trakt_watched", "trakt:watched"),
        ("catalog.list.by_genre", "by_genre"),  # filtrage serveur explicite (il faut un genre)
    ],
}

PAGE_SIZE = 24
SERVER_PAGE_LIMIT = 100  # param `limit` envoyé au daemon (ListParam/LimitParam)

# Les genres ne sont plus hardcodes (union films + series) : ils viennent de
# GET /api/{kind}/genres?lang (client.genres(kind), localises par kind), charges
# en arriere-plan au __init__ (_start_genres) et mis en cache par kind.


def _year_of(r) -> str:
    """Année affichable d'un item (déléguée au helper partagé thumbnails.year_of)."""
    return year_of(r)


def _rating_of(r) -> float:
    extra = r.extra if isinstance(r.extra, dict) else {}
    try:
        return float(extra.get("rating") or extra.get("vote_average") or 0)
    except (TypeError, ValueError):
        return 0.0


def _matches_genre(r, genre_id: int, genre_name: str | None) -> bool:
    """Vrai si l'item porte le genre demandé (extra["genre_ids"], ou extra["genres"]
    avec id == genre_id, ou nom == nom localisé du genre)."""
    extra = r.extra if isinstance(r.extra, dict) else {}
    if genre_id in (extra.get("genre_ids") or []):
        return True
    for g in extra.get("genres") or []:
        if isinstance(g, dict):
            if g.get("id") == genre_id:
                return True
            if genre_name and str(g.get("name") or "") == genre_name:
                return True
        elif genre_name and str(g) == genre_name:
            return True
    return False


class _ListWorker(QThread):
    """Chargement d'une liste TMDB dans un thread : l'UI ne doit pas geler."""

    done = Signal(object)  # list (genres) ou MediaPage (list_page/trakt_page)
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

    MAX_LOADED = 500  # cap d'auto-chargement : on n'enchaîne plus les pages serveur au-delà

    def __init__(self, client: ElementumClient, kind: str = "movies") -> None:
        super().__init__()
        self._graveyard: list = []  # workers annulés : ref gardée jusqu'à leur fin réelle
        self._genre_cache: dict = {}  # kind -> genres déjà fetchés (cache porté par le widget, isolé entre instances)
        self.client = client
        self.kind = kind if kind in LISTS_BY_KIND else "movies"
        self._theme = "dark"  # propagated via set_theme (F12)
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs", theme=self._theme)
        self.loader.loaded.connect(self._on_thumbnail)
        self._thumb_items: dict[str, object] = {}  # cle vignette -> item de la grille (O(1))
        self._last_open: dict[str, float] = {}  # debounce des ouvertures (double-clic = 2 signaux)
        self.all_results: list[TorrentResult] = []
        self.page = 0
        self.server_page = 0  # dernière page serveur chargée (param page)
        self.server_exhausted = False
        self._pending_advance = False  # « suivant » a déclenché un fetch serveur : avancer d'une page après append  # True quand le serveur n'a plus de résultats
        self._worker: _ListWorker | None = None
        self._loaded = False  # chargement lazy : au premier affichage de l'onglet
        self._discover_available = True  # False après un 404 de /api/{kind}/discover (daemon non patché)
        self.destroyed.connect(self.stop)  # jamais de QThread detruit en vol (abort du process)
        self.destroyed.connect(self.loader.stop)  # stoppe aussi les fetchs de vignettes en vol

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        # --- barre du haut : liste + compteur + bouton « Filtres » + retry ---
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.list_filter = QComboBox()
        self.list_filter.addItems([tr(key) for key, _ in LISTS_BY_KIND[self.kind]])
        self.list_filter.currentIndexChanged.connect(self.reload)
        bar.addWidget(filter_pair(tr("catalog.list"), self.list_filter))

        bar.addStretch(1)
        # le compteur vit dans la 1re ligne : jamais rogné par les filtres du volet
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

        # --- corps : contenu à gauche (stretch), volet latéral des filtres à droite ---
        body = QHBoxLayout()
        body.setSpacing(8)
        layout.addLayout(body, 1)

        self.sort_order = QComboBox()
        self.sort_order.addItems([tr("filter.sort.relevance"), tr("filter.sort.title"), tr("filter.sort.year"), tr("filter.sort.rating")])
        self.sort_order.currentIndexChanged.connect(self._render_page)

        # --- volet latéral repliable (bouton « Filtres ») : chips + filtres + panneau avancé ---
        # volet en SURIMPRESSION : enfant du widget, positionné manuellement
        # (resizeEvent) -> la grille ne bouge pas à l'ouverture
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
        # chips des filtres actifs en tête du volet : recalculés à chaque _render_page
        self.chips = FilterChips()
        dlay.addWidget(self.chips)
        # filtres en colonne pleine largeur : labels alignés, contrôles qui s'étirent
        fbar = QVBoxLayout()
        fbar.setSpacing(8)
        self.genre_filter = QComboBox()
        self.genre_filter.addItem(tr("filter.genre.all"), None)  # peuplee depuis l'API (_start_genres)
        # la liste choisie reste la SOURCE : genre/année filtrent côté client (sauf "by_genre")
        self.genre_filter.currentIndexChanged.connect(self._on_source_filter_changed)
        fbar.addWidget(filter_pair(tr("filter.genre") + " :", self.genre_filter))

        self.year_filter = QSpinBox()
        self.year_filter.setRange(1870, 2100)  # bornes validees cote serveur (catalog.go)
        self.year_filter.setSpecialValueText(tr("filter.year.all"))  # value == minimum -> "Toutes"
        self.year_filter.setMaximumWidth(110)
        # connect apres setRange : pas de valueChanged parasite pendant le __init__
        self.year_filter.valueChanged.connect(self._on_source_filter_changed)
        fbar.addWidget(filter_pair(tr("filter.year") + " :", self.year_filter))

        self.rating_filter = QComboBox()
        self.rating_filter.addItem(tr("filter.rating.all"), None)
        for note in (6.0, 7.0, 8.0, 9.0):
            self.rating_filter.addItem(f"≥ {note:g}", note)
        self.rating_filter.currentIndexChanged.connect(self._render_page)
        fbar.addWidget(filter_pair(tr("filter.rating") + " :", self.rating_filter))

        self.watched_filter = QComboBox()
        self.watched_filter.addItem(tr("filter.watched.all"), None)
        self.watched_filter.addItem(tr("filter.watched.unwatched"), "unwatched")
        self.watched_filter.addItem(tr("filter.watched.watched"), "watched")
        self.watched_filter.currentIndexChanged.connect(self._render_page)
        fbar.addWidget(filter_pair(tr("filter.watched") + " :", self.watched_filter))

        self.library_filter = QComboBox()
        self.library_filter.addItem(tr("filter.library.all"), None)
        self.library_filter.addItem(tr("filter.library.in"), "in")
        self.library_filter.addItem(tr("filter.library.out"), "out")
        self.library_filter.currentIndexChanged.connect(self._render_page)
        fbar.addWidget(filter_pair(tr("filter.library") + " :", self.library_filter))

        fbar.addWidget(filter_pair(tr("filter.sort") + " :", self.sort_order))

        self.adv_btn = QPushButton(tr("catalog.filter.advanced"))
        self.adv_btn.setObjectName("secondary")
        self.adv_btn.setCheckable(True)
        self.adv_btn.toggled.connect(self._toggle_advanced)
        fbar.addWidget(self.adv_btn)
        fbar.addStretch(1)
        dlay.addLayout(fbar)

        # --- panneau « Découverte avancée » (repliable) : filtrage SERVEUR via
        # GET /api/{kind}/discover (patch daemon 0003) ; sur 404 (daemon non patché),
        # repli sur by_genre + filtres client-side et le 404 est mémorisé ---
        self.advanced_panel = QWidget()
        abar = FlowLayout(self.advanced_panel)
        abar.setContentsMargins(0, 0, 0, 0)
        abar.setSpacing(8)
        self.adv_genre_picker = GenrePicker("catalog.adv.genres",
                                            [("catalog.adv.mode.or", "|"), ("catalog.adv.mode.and", ",")])
        self.adv_genre_picker.changed.connect(self._apply_advanced)
        abar.addWidget(self.adv_genre_picker)
        self.adv_lang = QComboBox()
        self.adv_lang.addItem(tr("catalog.adv.all"), None)
        for code in ("fr", "en", "ja", "ko", "de", "es", "it", "pt", "zh", "ru"):
            self.adv_lang.addItem(code, code)
        abar.addWidget(filter_pair(tr("catalog.adv.language") + " :", self.adv_lang))
        self.adv_country = QComboBox()
        self.adv_country.addItem(tr("catalog.adv.all"), None)
        for code in ("FR", "US", "GB", "JP", "KR", "DE", "CN"):
            self.adv_country.addItem(code, code)
        abar.addWidget(filter_pair(tr("catalog.adv.country") + " :", self.adv_country))
        # « Depuis » + « Jusqu'en » dans UNE paire indivisible (jamais wrapés l'un sans l'autre)
        years_box = QWidget()
        ybox = QHBoxLayout(years_box)
        ybox.setContentsMargins(0, 0, 0, 0)
        ybox.setSpacing(8)
        self.adv_year_from = QSpinBox()
        self.adv_year_from.setRange(1870, 2100)
        self.adv_year_from.setSpecialValueText(tr("catalog.adv.years.from"))  # value == min -> « Depuis »
        self.adv_year_from.setMaximumWidth(90)
        ybox.addWidget(self.adv_year_from)
        self.adv_year_to = QSpinBox()
        self.adv_year_to.setRange(1870, 2100)
        self.adv_year_to.setValue(2100)
        self.adv_year_to.setSpecialValueText(tr("catalog.adv.years.to"))  # value == max -> « Jusqu'en »
        self.adv_year_to.setMaximumWidth(90)
        ybox.addWidget(self.adv_year_to)
        abar.addWidget(filter_pair(tr("catalog.adv.years") + " :", years_box))
        self.adv_sort = QComboBox()
        # sort_by whitelisté côté daemon (patch 0003) ; release_date/title résolus par kind
        for key, val in (("catalog.adv.sort.popularity", "popularity.desc"),
                         ("catalog.adv.sort.rating", "vote_average.desc"),
                         ("catalog.adv.sort.votes", "vote_count.desc"),
                         ("catalog.adv.sort.date.desc", "release_date.desc"),
                         ("catalog.adv.sort.date.asc", "release_date.asc"),
                         ("catalog.adv.sort.title", "title.asc")):
            self.adv_sort.addItem(tr(key), val)
        abar.addWidget(filter_pair(tr("catalog.adv.sort") + " :", self.adv_sort))
        self.adv_rating = QSpinBox()
        self.adv_rating.setRange(0, 10)
        self.adv_rating.setSpecialValueText(tr("catalog.adv.all"))  # 0 -> « Toutes »
        self.adv_rating.setMaximumWidth(70)
        abar.addWidget(filter_pair(tr("catalog.adv.rating") + " :", self.adv_rating))
        abar.addStretch(1)
        # tout changement d'un contrôle du panneau relance le chargement (dernier état gagne)
        self.adv_lang.currentIndexChanged.connect(self._apply_advanced)
        self.adv_country.currentIndexChanged.connect(self._apply_advanced)
        self.adv_year_from.valueChanged.connect(self._apply_advanced)
        self.adv_year_to.valueChanged.connect(self._apply_advanced)
        self.adv_sort.currentIndexChanged.connect(self._apply_advanced)
        self.adv_rating.valueChanged.connect(self._apply_advanced)
        self.advanced_panel.setVisible(False)
        dlay.addWidget(self.advanced_panel)
        # alignement de la colonne filtres : tous les labels à la largeur du plus
        # large, contrôles en stretch -> tous les contrôles démarrent au même x
        # (les paires du panneau avancé, lui, restent en FlowLayout)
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
            # label en Fixed : un contrôle capé en largeur (ex. spinbox année) ne
            # rejette pas l'espace restant sur le label
            lab.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
            ctrls[0].setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            pair.layout().setStretch(1, 1)
            # aligne à gauche : un contrôle capé en largeur ne fait pas centrer la paire
            pair.layout().setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        dlay.addStretch(1)
        dscroll.setWidget(din)
        dl = QVBoxLayout(self.drawer)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(dscroll)
        # pas de QGraphicsDropShadowEffect ici : sur un enfant positionné
        # manuellement (hors layout), l'effet empeche le widget d'etre peint.

        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)

        left = QWidget()
        llayout = QVBoxLayout(left)
        llayout.setContentsMargins(0, 0, 0, 0)
        llayout.setSpacing(8)
        self.grid = CardGrid()
        self.grid.setObjectName("cardGrid")
        self.grid.set_card_icon_fn(self._card_icon)  # hover : overlay + meta (2026-12-13)
        self.grid.set_grid_mode(True)  # grille pleine largeur, colonnes explicites (2026-12-14)
        self.grid.card_size_changed.connect(self._refit_cards)
        self.grid.clicked.connect(self._on_open)
        self.grid.itemActivated.connect(self._on_open)  # Entrée clavier
        # skeletons shimmer pendant le chargement, AU-DESSUS de la grille (meme pattern
        # que search_tab / anime_tab) : la grille reste visible -> card_size jamais périmée
        from .skeleton import SkeletonGrid
        self.skeletons = SkeletonGrid(self.grid, rows=2)  # épouse la grille réelle (colonnes + taille)
        self.skeletons.setVisible(False)
        llayout.addWidget(self.skeletons)
        llayout.addWidget(self.grid, 1)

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
        self.content_page = left
        self.stack.addWidget(self.content_page)
        # pas de reload() ici : le chargement est lazy (ensure_loaded à l'ouverture de l'onglet)
        self._genre_worker: _ListWorker | None = None
        self._start_genres()  # genres /api/{kind}/genres en arriere-plan (cache par kind)

    def ensure_loaded(self) -> None:
        """Charge la liste courante une seule fois, à l'ouverture de l'onglet.
        En cas d'échec, _loaded reste False : la prochaine ouverture retente."""
        self.ensure_genres()  # le daemon démarre APRÈS la MainWindow : le 1er fetch peut avoir échoué
        if self._loaded:
            return
        self.reload()

    def ensure_genres(self) -> None:
        """Retente le chargement des genres si la combo est encore vide (le fetch du
        __init__ a pu échouer : le daemon ne démarre qu'après la MainWindow).
        Idempotent : cache peuplée, combo déjà peuplée ou worker en cours -> no-op."""
        if self._genre_cache.get(self.kind):
            return
        if self.genre_filter.count() > 1:
            return
        wk = self._genre_worker
        if wk is not None and wk.isRunning():
            return
        self._start_genres()

    def _start_genres(self) -> None:
        """Charge les genres localises depuis /api/{kind}/genres (client.genres) en
        arriere-plan ; mis en cache par kind pour ne pas refetch au switch Films/Séries."""
        cached = self._genre_cache.get(self.kind)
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
        self._genre_cache[self.kind] = list(genres)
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
        # le panneau avancé reprend les mêmes genres (multi-sélection checkable)
        self.adv_genre_picker.set_genres([(str(g.get("name") or g["id"]), g["id"])
                                          for g in genres if isinstance(g, dict) and g.get("id") is not None])

    def stop(self) -> None:
        """Arrete le worker en cours (appele a la fermeture de la fenetre :
        un QThread detruit en vol fait avorter le process)."""
        from .workers import cancel_worker

        worker, self._worker = self._worker, None
        cancel_worker(worker, self._graveyard)
        gworker, self._genre_worker = self._genre_worker, None
        cancel_worker(gworker, self._graveyard)  # le worker des genres aussi

    def reload(self) -> None:
        """Recharge la SOURCE choisie depuis la page 1 du serveur (changement de
        liste, ou de genre/année quand la liste courante est "by_genre")."""
        if self._worker is not None and self._worker.isRunning():
            self._release_worker()  # annulation coopérative (graveyard), puis on relance avec l'état courant
        self.retry_btn.setVisible(False)  # un nouveau chargement part : plus d'erreur affichée
        self.page = 0
        self.server_page = 0
        self.server_exhausted = False
        self._pending_advance = False  # « suivant » a déclenché un fetch serveur : avancer d'une page après append
        self.all_results = []
        self._load_server_page(first=True)

    def _on_source_filter_changed(self) -> None:
        """Genre/année : la liste choisie reste la source. Seule l'entrée explicite
        « by_genre » filtre côté serveur (il lui faut un genre) -> reload ; sinon le
        filtrage est client-side sur les items chargés -> simple re-rendu."""
        _, list_name = LISTS_BY_KIND[self.kind][self.list_filter.currentIndex()]
        if list_name == "by_genre":
            self.reload()
        else:
            self._render_page()

    def _toggle_drawer(self, checked: bool) -> None:
        """Bouton « Filtres » : ouvre/ferme le volet latéral (en surimpression, animé en slide)."""
        from . import motion

        if checked:
            self._position_drawer()
            target = self.drawer.geometry()
            self.drawer.setVisible(True)
            self.drawer.raise_()  # au-dessus de la grille
            motion.slide_in(self.drawer, target, from_dx=24, keep=self._drawer_anims)
        else:
            target = self.drawer.geometry()
            motion.slide_out(self.drawer, target.x() + 24,
                             on_done=lambda: self.drawer.setVisible(False), keep=self._drawer_anims)

    def _position_drawer(self) -> None:
        """Positionne le volet en overlay : à droite, sur la hauteur de la zone contenu
        (la grille dessous ne bouge pas)."""
        area = self.stack.geometry()  # coordonnées relatives au widget (layout racine)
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

    def _apply_advanced(self) -> None:
        """Un filtre du panneau avancé change -> rechargement depuis la page 1
        (reload() garantit que le dernier état gagne si un chargement tourne)."""
        self.reload()

    def _set_checked_genres(self, ids, mode=None) -> None:
        """Coche les genres du panneau avancé (par id) sans émettre de signaux ;
        mode ',' = ET, '|' = OU."""
        self.adv_genre_picker.set_checked(list(ids))
        if mode is not None:
            self.adv_genre_picker.set_mode(mode)

    def _advanced_genre_ids(self) -> list:
        return list(self.adv_genre_picker.checked())

    def _advanced_params(self) -> dict:
        """Params non par défaut du panneau avancé -> query de /api/{kind}/discover
        (patch 0003). Dictionnaire vide = aucun filtre avancé -> comportement courant."""
        params = {}
        ids = self._advanced_genre_ids()
        if ids:
            sep = self.adv_genre_picker.mode() or "|"
            params["with_genres"] = sep.join(str(i) for i in ids)
        lang = self.adv_lang.currentData()
        if lang:
            params["with_original_language"] = lang
        country = self.adv_country.currentData()
        if country:
            params["with_origin_country"] = country
        y_from = self.adv_year_from.value()
        if y_from != self.adv_year_from.minimum():
            params["date.gte"] = str(y_from)
        y_to = self.adv_year_to.value()
        if y_to != self.adv_year_to.maximum():
            params["date.lte"] = str(y_to)
        sort = self.adv_sort.currentData()
        if sort and sort != "popularity.desc":
            params["sort_by"] = sort
        rating = self.adv_rating.value()
        if rating > 0:
            params["vote_average.gte"] = str(rating)
            params["vote_count.gte"] = "50"  # écarte les notes à peu de votes
        return params

    def _load_server_page(self, first: bool = False) -> None:
        """Charge une page serveur de la SOURCE choisie (la liste ne bascule jamais
        silencieusement à cause d'un filtre).

        - entrée `trakt:<chart>` -> /api/trakt/{kind}/lists/<chart> (MediaPage)
        - entrée `by_genre` -> filtre serveur (genre requis ; sans genre -> popular)
        - toute autre liste -> liste TMDB choisie ; genre/année filtrés côté client
        """
        if self._worker is not None and self._worker.isRunning():
            return
        _, list_name = LISTS_BY_KIND[self.kind][self.list_filter.currentIndex()]
        genre_id = self.genre_filter.currentData()
        # value == minimum -> "Toutes" -> pas de filtre année
        year = None if self.year_filter.value() == self.year_filter.minimum() else self.year_filter.value()
        page = self.server_page + 1
        if list_name.startswith("trakt:"):
            chart = list_name.split(":", 1)[1]
            kind = "shows" if self.kind == "shows" else "movies"
            fn = lambda: self.client.trakt_page(kind, chart, page=page, limit=SERVER_PAGE_LIMIT)
        elif list_name == "by_genre" and genre_id is not None:
            # entrée explicite "Par genre" : genre/année partent côté serveur
            fn = lambda: self.client.list_page(self.kind, "by_genre", genre=genre_id, year=year,
                                              page=page, limit=SERVER_PAGE_LIMIT)
        elif list_name == "by_genre":
            # "by_genre" sans genre : repli sur la liste populaire (année si renseignée)
            fn = lambda: self.client.list_page(self.kind, "popular", year=year,
                                              page=page, limit=SERVER_PAGE_LIMIT)
        else:
            # la liste choisie RESTE la source : genre/année ne sont PAS envoyés au
            # serveur, ils filtrent côté client sur les items chargés (_filtered)
            fn = lambda: self.client.list_page(self.kind, list_name, page=page, limit=SERVER_PAGE_LIMIT)
        adv = self._advanced_params()
        if adv:
            # panneau « Découverte avancée » actif
            genre_ids = self._advanced_genre_ids()
            if genre_ids:
                # fallback (daemon non patché) : by_genre avec le 1er genre avancé coché
                fallback_fn = lambda: self.client.list_page(self.kind, "by_genre", genre=genre_ids[0],
                                                           year=year, page=page, limit=SERVER_PAGE_LIMIT)
            else:
                fallback_fn = fn  # pas de genre avancé : la liste choisie reste la source
            if self._discover_available:
                base_fn = fallback_fn

                def fn():  # noqa: F811 — la source devient /api/{kind}/discover
                    try:
                        return self.client.discover_page(self.kind, adv, page=page, limit=SERVER_PAGE_LIMIT)
                    except DaemonError as exc:
                        if getattr(exc, "status", None) != 404:
                            raise
                        # daemon non patché (pas de /api/{kind}/discover) : on mémorise le 404
                        # (pas de nouvel essai à chaque chargement) et on retombe sur la source
                        # courante. NB : simple écriture d'attribut depuis le worker (documenté ici).
                        self._discover_available = False
                        return base_fn()
            else:
                fn = fallback_fn  # 404 déjà vu : directement le fallback, sans retenter discover
        if first:
            self.grid.clear()  # m17 : pas d'ancienne grille pendant le chargement
            self._thumb_items.clear()
            self.count_label.setText(tr("catalog.loading"))
            self.skeletons.setVisible(True)  # skeletons tant que pas charge
        self.list_filter.setEnabled(False)
        worker = _ListWorker(fn)
        worker.done.connect(lambda result, first=first: self._on_server_page(result, first))
        worker.failed.connect(self._on_list_failed)
        self._worker = worker
        worker.start()

    def _on_server_page(self, page, first: bool) -> None:
        """Réception d'une page serveur (MediaPage) : l'épuisement se lit sur la
        meta exacte total_pages (repli len < limit si la meta est absente)."""
        self._release_worker()
        if hasattr(page, "items"):
            meta = page
            results = list(page.items or [])
        else:  # compat : liste nue
            meta = None
            results = list(page)
        if meta is not None:
            self.server_page = max(self.server_page, int(meta.page or self.server_page + 1))
            self.server_exhausted = int(meta.page or 1) >= int(meta.total_pages or 1)
        else:
            self.server_page += 1
            self.server_exhausted = len(results) < SERVER_PAGE_LIMIT
        if first:
            self.all_results = list(results)
        else:
            self.all_results += list(results)
        if len(self.all_results) >= self.MAX_LOADED:
            self.server_exhausted = True  # cap d'auto-chargement atteint
        if self._pending_advance and not first:
            self.page += 1  # un clic sur « suivant » affiche la page fetchée (avant : 2 clics)
        self._pending_advance = False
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
        self.retry_btn.setVisible(True)  # le bouton existe pour ça : proposer de réessayer
        self._render_page()

    def _genre_name(self, genre_id):
        if genre_id is None:
            return None
        idx = self.genre_filter.findData(genre_id)
        return self.genre_filter.itemText(idx) if idx >= 0 else None

    def _current_year(self):
        return None if self.year_filter.value() == self.year_filter.minimum() else self.year_filter.value()

    def _has_active_filters(self) -> bool:
        return (self.genre_filter.currentData() is not None
                or self._current_year() is not None
                or self.rating_filter.currentData() is not None
                or self.watched_filter.currentData() is not None
                or self.library_filter.currentData() is not None
                or bool(self._advanced_params()))

    def _reset_advanced(self) -> None:
        """Remet le panneau « Découverte avancée » à ses valeurs par défaut puis
        recharge la source (via _apply_advanced -> reload)."""
        self.adv_genre_picker.set_checked([])
        self.adv_genre_picker.set_mode("|")
        for combo in (self.adv_lang, self.adv_country, self.adv_sort):
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        for spin in (self.adv_year_from, self.adv_year_to, self.adv_rating):
            spin.blockSignals(True)
        self.adv_year_from.setValue(self.adv_year_from.minimum())
        self.adv_year_to.setValue(self.adv_year_to.maximum())
        self.adv_rating.setValue(0)
        for spin in (self.adv_year_from, self.adv_year_to, self.adv_rating):
            spin.blockSignals(False)
        self._apply_advanced()

    def _update_chips(self) -> None:
        """Chips des filtres actifs : un chip par filtre non par défaut. Le reset
        remet le widget à sa valeur par défaut — le signal connecté à chaque
        contrôle décide alors du rechargement : _render_page() pour un pur filtre
        client-side, reload() quand ça change la source (liste « by_genre »)."""
        chips = []
        if self.genre_filter.currentData() is not None:
            chips.append(("genre", f"{tr('filter.genre')} : {self.genre_filter.currentText()}",
                          lambda: self.genre_filter.setCurrentIndex(0)))
        year = self._current_year()
        if year is not None:
            chips.append(("year", f"{tr('filter.year')} : {year}",
                          lambda: self.year_filter.setValue(self.year_filter.minimum())))
        if self.rating_filter.currentData() is not None:
            chips.append(("rating", f"{tr('filter.rating')} : {self.rating_filter.currentText()}",
                          lambda: self.rating_filter.setCurrentIndex(0)))
        if self.watched_filter.currentData() is not None:
            chips.append(("watched", f"{tr('filter.watched')} : {self.watched_filter.currentText()}",
                          lambda: self.watched_filter.setCurrentIndex(0)))
        if self.library_filter.currentData() is not None:
            chips.append(("library", f"{tr('filter.library')} : {self.library_filter.currentText()}",
                          lambda: self.library_filter.setCurrentIndex(0)))
        if self._advanced_params():
            chips.append(("advanced", tr("catalog.filter.advanced"), self._reset_advanced))
        self.chips.set_chips(chips)
        # badge du bouton « Filtres » : nombre de filtres actifs
        self.filters_btn.setText(tr("catalog.filters") + (f" ({len(chips)})" if chips else ""))

    def _filtered(self) -> list[TorrentResult]:
        """Filtres CLIENT-SIDE sur les items chargés (la source = la liste choisie) :
        genre (ids/noms), année, note min., vu, bibliothèque. Une valeur None dans
        l'extra d'un item ne filtre jamais cet item."""
        genre_id = self.genre_filter.currentData()
        genre_name = self._genre_name(genre_id)
        year = self._current_year()
        rating_min = self.rating_filter.currentData()
        watched = self.watched_filter.currentData()
        library = self.library_filter.currentData()
        adv = self._advanced_params()
        # filtres avancés appliqués côté client SEULEMENT en fallback (404 : pas de discover)
        adv_client = bool(adv) and not self._discover_available
        if adv_client:
            adv_ids = self._advanced_genre_ids()
            adv_sep = self.adv_genre_picker.mode() or "|"
            adv_y_from = self.adv_year_from.value()
            adv_y_to = self.adv_year_to.value()
            adv_rmin = self.adv_rating.value()
        else:
            adv_ids, adv_sep, adv_y_from, adv_y_to, adv_rmin = [], None, 0, 0, 0
        items = []
        for r in self.all_results:
            extra = r.extra if isinstance(r.extra, dict) else {}
            if adv_client:
                if adv_ids:
                    hits = [_matches_genre(r, gid, self._genre_name(gid)) for gid in adv_ids]
                    if (adv_sep == "," and not all(hits)) or (adv_sep != "," and not any(hits)):
                        continue
                if adv_y_from != self.adv_year_from.minimum() or adv_y_to != self.adv_year_to.maximum():
                    try:
                        yi = int(_year_of(r))
                    except ValueError:
                        yi = 0
                    if yi == 0 or yi < adv_y_from or yi > adv_y_to:
                        continue
                if adv_rmin > 0 and _rating_of(r) < adv_rmin:
                    continue
            if genre_id is not None and not _matches_genre(r, genre_id, genre_name):
                continue
            if year is not None and _year_of(r) != str(year):
                continue
            if rating_min is not None and _rating_of(r) < float(rating_min):
                continue
            w = extra.get("watched")
            if watched == "unwatched" and w is True:
                continue
            if watched == "watched" and w is False:
                continue
            lib = extra.get("in_library")
            if library == "in" and lib is False:
                continue
            if library == "out" and lib is True:
                continue
            items.append(r)
        sort = self.sort_order.currentText()
        if sort == tr("filter.sort.title"):
            items.sort(key=lambda r: r.title.lower())
        elif sort == tr("filter.sort.year"):
            items.sort(key=lambda r: _year_of(r), reverse=True)
        elif sort == tr("filter.sort.rating"):
            items.sort(key=_rating_of, reverse=True)
        return items

    def _card_icon(self, item, hover: bool = False) -> None:
        """Icône de la card (repos ou hover) : poster + chip qualité + badge année +
        overlay + ligne meta au hover. Sert au rendu initial, à l'arrivée des
        vignettes, au rethème ET au survol (set_card_icon_fn)."""
        r = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(r, TorrentResult):
            return
        pix = self.loader.get(r.title) or placeholder_pixmap(r.title, theme=self._theme)
        item.setIcon(compose_card(pix, r.title, r.quality, year=_year_of(r) or None, theme=self._theme,
                                  hover=hover, meta=card_meta(r), **card_flags(r)))

    def _render_page(self) -> None:
        self.skeletons.setVisible(False)  # resultats recus/erreur -> plus de skeletons
        items = self._filtered()
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.page = min(self.page, pages - 1)
        self.grid.clear()
        self._thumb_items.clear()
        shown = items[self.page * PAGE_SIZE : (self.page + 1) * PAGE_SIZE]
        for r in shown:
            item = CardItem()
            item.setSizeHint(self.grid.card_size() + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip(r.title)
            self.grid.addItem(item)
            self._thumb_items[r.title] = item
            self._card_icon(item)
            url = r.extra.get("poster") or r.extra.get("image") or r.extra.get("backdrop") if isinstance(r.extra, dict) else None
            self.loader.request(r.title, url, r.title)
        self.page_label.setText(tr("pager.page_short").format(cur=self.page + 1, total=pages))
        self.prev_btn.setEnabled(self.page > 0)
        can_load_more = not self.server_exhausted and len(self.all_results) < self.MAX_LOADED
        self.next_btn.setEnabled(self.page < pages - 1 or can_load_more)
        if self._has_active_filters():
            self.count_label.setText(tr("catalog.count.filtered").format(
                shown=tr_plural("catalog.count.shown", len(items)),
                loaded=tr_plural("catalog.count.loaded", len(self.all_results)),
            ))
        else:
            self.count_label.setText(tr("catalog.count").format(n=len(items)))
        self._update_chips()  # chips des filtres actifs, au même endroit que count_label
        self.list_filter.setEnabled(self._worker is None)
        # la grille etait masquée pendant le chargement (page skeletons) : reflow maintenant
        # que les items existent pour recalculer card_size et corriger les sizeHint
        self.grid.refresh_layout()
        # auto-load (C3) : page filtrée vide mais le serveur a encore des résultats ->
        # on charge la page serveur suivante (son handler _on_server_page re-rendra)
        if not shown and self.server_page > 0 and can_load_more:
            self._load_server_page()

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
        elif not self.server_exhausted and len(self.all_results) < self.MAX_LOADED:
            # dernière page client atteinte mais le serveur a encore des résultats
            self._pending_advance = True  # après l'append, on affiche la page suivante (constat #17)
            self._load_server_page()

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
        if isinstance(result, TorrentResult):
            self.open_media.emit(result)  # la page detail appartient a MainWindow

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
