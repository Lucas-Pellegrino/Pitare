"""Onglet Anime : catalogue TMDB (discover) en grille de cards.

Listes /api/{movies,shows}/discover (patch daemon 0004+) restreintes aux animés
(genre 16 + keyword 210024, pool par origines patch 0006). Les items du daemon
sont déjà des TorrentResult avec tmdb_id en extra : ouverts tels quels dans la
MediaDetailPage partagee.
"""

from __future__ import annotations

import datetime
import logging
import time
from pathlib import Path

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
    QVBoxLayout,
    QWidget,
)

from ..config import default_config_dir
from ..daemon.client import ElementumClient, TorrentResult, anime_tmdb_params
from ..i18n import tr
from .card_grid import CardGrid, CardItem
from .filter_chips import FilterChips, filter_pair
from .genre_picker import GenrePicker
from .flow_layout import FlowLayout
from .thumbnails import CARD_SIZE, ThumbnailLoader, card_meta, compose_card, placeholder_pixmap, year_of

log = logging.getLogger(__name__)

PAGE_SIZE = 24

# (clé i18n, preset) : preset = {"kind": "shows"|"movies", "params": {...}} pour
# /api/{kind}/discover. with_genres=16 (Animation) + with_keywords=210024 ("anime")
# -> 100% ja (mesuré 2026-12-13), posés par anime_tmdb_params().
LISTS = [
    ("anime.list.tmdb_recent", {"kind": "shows", "params": {"air_days": 30, "sort": "last_air_date.desc"}}),  # defaut : sorties recentes TMDB
    ("anime.list.tmdb_popular", {"kind": "shows", "params": {"sort": "popularity.desc"}}),
    ("anime.list.tmdb_top", {"kind": "shows", "params": {"sort": "vote_average.desc"}}),
    ("anime.list.tmdb_movies", {"kind": "movies", "params": {"sort": "popularity.desc"}}),
]

COUNTRIES = [None, "JP", "CN", "KR", "TW"]

# Sorts TMDB (whitelist sort_by du daemon 0003+0005)
SORTS = [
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

class _FetchWorker(QThread):
    """Chargement discover TMDB dans un thread : l'UI ne doit pas geler."""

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
                log.exception("fetch anime")
                self.failed.emit(str(exc))


class AnimeTab(QWidget):
    open_media = Signal(object)  # fiche anime -> page detail partagee de MainWindow

    def __init__(self, client: ElementumClient, cache_dir=None) -> None:
        super().__init__()
        self._graveyard: list = []  # workers annulés : ref gardée jusqu'à leur fin réelle
        self.client = client
        self._theme = "dark"  # propagated via set_theme (F12)
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs", theme=self._theme)
        self.loader.loaded.connect(self._on_thumbnail)
        self._thumb_items: dict[str, object] = {}  # cle vignette -> item de la grille (O(1))
        self._last_open: dict[str, float] = {}  # debounce des ouvertures (double-clic = 2 signaux)
        self.entries: list = []
        self.page = 0
        self._pending_page = 1  # page demandee par le fetch en cours (append)
        self._has_more = False   # page suivante disponible côté serveur
        self._total = 0          # total de résultats côté serveur
        self._worker: _FetchWorker | None = None
        self._tmdb_discover = True   # optimiste ; corrigé par /api/discover/params (patch 0004)
        self._tmdb_last_air = True   # optimiste ; corrigé par /api/discover/params (patch 0005)
        self._anime_pool_ok = True   # optimiste ; corrigé par /api/discover/params (patch 0006+)
        self._origins: list[str] = ["FR"]  # pool anime TMDB (patch 0006) ; maj via set_origins
        self._caps_received = False  # caps reçues au moins une fois (même si daemon vieux)
        self._tmdb_page_num = 1      # dernière page TMDB chargée (per_page = PAGE_SIZE)
        self._error_message = ""     # message d'erreur affiché tant qu'aucun reload n'a réussi
        self.destroyed.connect(self.stop)  # jamais de QThread detruit en vol (abort du process)
        self.destroyed.connect(self.loader.stop)  # stoppe aussi les fetchs de vignettes en vol

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.list_filter = QComboBox()
        self.list_filter.addItems([tr(key) for key, _ in LISTS])
        self.list_filter.currentIndexChanged.connect(self._on_list_changed)
        bar.addWidget(self.list_filter)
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
        # le preset de tri de la liste par defaut synchronise la combo AVANT le 1er chargement
        _preset_sort = (LISTS[0][1].get("params") or {}).get("sort")
        if _preset_sort:
            _i = self.sort_filter.findData(_preset_sort)
            if _i >= 0:
                self.sort_filter.setCurrentIndex(_i)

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

        # --- filtres discover TMDB en colonne dans le volet ---
        fbar = QVBoxLayout()
        fbar.setSpacing(8)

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
        self.reload()
        self._start_genres()
        self.ensure_discover_caps()  # le daemon démarre APRÈS la MainWindow : le 1er fetch peut échouer

    def _start_genres(self) -> None:
        """Charge la liste des genres TMDB (id+name) en arrière-plan."""
        from .workers import bind_worker

        kind = self._current_list()[1].get("kind", "shows")
        worker = _FetchWorker(lambda: self.client.genres(kind))
        worker.done.connect(self._on_genres)
        worker.failed.connect(lambda msg: None)  # sans genres, le filtre reste sur 'Tous'
        bind_worker(self, "_genre_worker", worker)  # ref gardée jusqu'au 'finished' réel
        worker.start()

    def ensure_genres(self) -> None:
        """Retente les genres si le fetch du __init__ a échoué (daemon absent).

        Idempotent : picker déjà peuplé ou worker en cours -> no-op.
        """
        if self.genre_picker.genres():
            return
        wk = self._genre_worker
        if wk is not None and wk.isRunning():
            return
        self._start_genres()

    def _on_genres(self, genres: list) -> None:
        items = []
        for g in genres:
            if isinstance(g, dict):
                items.append((str(g.get("name") or g.get("id")), g.get("id")))
            else:
                items.append((str(g), str(g)))
        self.genre_picker.set_genres(items)

    def _current_list(self) -> tuple:
        """Entrée (clé i18n, preset) actuellement sélectionnée dans la combo."""
        return LISTS[self.list_filter.currentIndex()]

    def _start_discover_caps(self) -> None:
        """Détecte en arrière-plan si le daemon supporte with_keywords/air_date (patch 0004)."""
        from .workers import bind_worker

        worker = _FetchWorker(lambda: self.client.discover_params())
        worker.done.connect(self._on_discover_caps)
        # Erreur de fetch : afficher l'erreur sans appeler _on_discover_caps({}),
        # qui dégraderait le tri en « daemon ancien ». ensure_discover_caps()
        # retentera à daemon-ready ; un vrai 404 passe par done({}).
        worker.failed.connect(self._on_failed)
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
        if not self._tmdb_last_air:
            # retire « Dernier épisode » de la combo si daemon < 0005
            current = self.sort_filter.currentData()
            self.sort_filter.blockSignals(True)
            self.sort_filter.clear()
            for key, val in SORTS:
                if str(val).startswith("last_air_date."):
                    continue
                self.sort_filter.addItem(tr(key), val)
            idx = self.sort_filter.findData(current)
            self.sort_filter.setCurrentIndex(idx if idx >= 0 else 0)
            self.sort_filter.blockSignals(False)
        if not self._tmdb_discover:
            # daemon trop ancien (pas de patch 0004) : aucune liste TMDB possible -> état erreur
            self._on_failed(tr("anime.tmdb.unavailable"))
            return
        if self._caps_received:
            self.reload()

    def set_origins(self, origins) -> None:
        """Origines d'animation du pool TMDB (settings.anime_tmdb_origins, patch daemon 0006).
        Recharge la liste courante si la valeur a changé."""
        codes = [str(o).upper() for o in (origins or []) if o]
        if codes == self._origins:
            return
        self._origins = codes
        self.reload()

    def _tmdb_request(self) -> tuple:
        """(kind, params discover) de l'entrée sélectionnée. last_air_date.* (patch
        0005) retombe sur popularity.desc si le daemon ne le whiteliste pas."""
        _key, preset = self._current_list()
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

    def _update_chips(self) -> None:
        """Chips des filtres actifs (année/note/tri/genre/pays/langue) : un chip par
        filtre non par défaut. Le reset remet le widget à défaut et le signal
        connecté appelle reload()."""
        chips = []
        if self.year_filter.currentData() is not None:
            chips.append(("year", f"{tr('anime.filter.year')} {self.year_filter.currentText()}",
                          lambda: self.year_filter.setCurrentIndex(0)))
        if self.rating_filter.currentData() is not None:
            chips.append(("rating", f"{tr('anime.filter.rating')} {self.rating_filter.currentText()}",
                          lambda: self.rating_filter.setCurrentIndex(0)))
        _key, kwargs = LISTS[self.list_filter.currentIndex()]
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
        # badge du bouton « Filtres » : nombre de filtres actifs
        self.filters_btn.setText(tr("catalog.filters") + (f" ({len(chips)})" if chips else ""))

    def _on_list_changed(self, idx: int) -> None:
        """Le preset de tri de la liste choisie synchronise la combo tri, puis reload."""
        _key, kwargs = LISTS[idx]
        preset_sort = (kwargs.get("params") or {}).get("sort")
        if preset_sort:
            i = self.sort_filter.findData(preset_sort)
            if i >= 0:
                self.sort_filter.blockSignals(True)
                self.sort_filter.setCurrentIndex(i)
                self.sort_filter.blockSignals(False)
        self._start_genres()  # genres du kind de la liste (shows/movies)
        self.reload()

    def reload(self) -> None:
        if self._worker is not None:
            self._release_worker()  # en cours -> annulé ; fini mais signal pas traité -> libéré ; on relance dans les deux cas
        self._error_message = ""
        self.page = 0
        self._tmdb_page_num = 1  # on repart de la page 1 discover (per_page = PAGE_SIZE)
        # daemon détecté comme trop ancien (caps reçues, pas de patch 0004) : pas de fetch, état erreur
        if self._caps_received and not self._tmdb_discover:
            self._on_failed(tr("anime.tmdb.unavailable"))
            return
        self.grid.clear()  # m17 : pas d'ancienne grille pendant le chargement
        self._thumb_items.clear()
        self.count_label.setText(tr("anime.loading"))
        self.skeletons.setVisible(True)  # skeletons tant que pas charge
        self._update_chips()  # les chips reflètent les filtres dès le changement (avant le retour serveur)
        kind, params = self._tmdb_effective_request()
        self._start(lambda: (True,) + self._tmdb_page(kind, params, 1))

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
        else:  # page suivante discover TMDB : on append ET on affiche la nouvelle page
            self.entries.extend(entries)
            self._tmdb_page_num = self._pending_page
            self.page += 1  # un seul clic sur › doit montrer la page fetchée (sinon 2 clics)
        self._has_more = bool(has_more)
        self._total = total
        self._render_page()

    def _on_failed(self, message: str) -> None:
        self._release_worker()
        self.entries = []
        self._error_message = message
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
            # l'item du daemon est déjà un TorrentResult (tmdb_id en extra)
            r = e
            cover = ""
            if isinstance(r.extra, dict):
                cover = r.extra.get("poster") or r.extra.get("image") or r.extra.get("backdrop") or ""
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
        self.next_btn.setEnabled(self.page < pages - 1 or self._has_more)  # page suivante côté serveur
        if self._error_message:
            # l'erreur persiste jusqu'au prochain reload réussi (ne pas l'écraser par le compteur)
            self.count_label.setText(tr("anime.error").format(exc=self._error_message))
        else:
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
        # page client pleine : si le serveur a une suite, la chercher (vraie pagination serveur)
        if not self._has_more or (self._worker is not None and self._worker.isRunning()):
            return
        self._pending_page = self._tmdb_page_num + 1
        kind, params = self._tmdb_effective_request()  # mêmes params que la page 1 (filtres UI inclus)
        self._start(lambda: (False,) + self._tmdb_page(kind, params, self._pending_page))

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
