"""Page detail plein ecran partagee (Recherche & Catalogue) : remplace l'ancien volet.

Navigation interne : fiche media -> saisons -> episodes -> streams, avec bouton
Retour (depile la pile interne, ou revient aux resultats via back_requested).

Rendu : banniere backdrop, poster, titre, meta, synopsis, puis la liste
(seasons / episodes / streams) en pleine largeur dans une zone scrollable.

Les appels longs (streams ~30 s mesures) tournent dans un QThread pour ne
pas geler l'UI. Etats : empty / loading / error (+ bouton Reessayer) / vues
de la pile de navigation.
"""

from __future__ import annotations

import threading
import time
from typing import Callable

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
    QPushButton,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import default_config_dir, load_settings
from ..daemon.client import DaemonError, ElementumClient, TorrentResult
from ..i18n import tr, tr_plural
from ..media import format_size
from PySide6.QtGui import QStandardItem, QStandardItemModel

from .card_grid import CardGrid, CardItem
from .rows import NumericTableItem, QualityTableItem, RecommendedRowDelegate, _RECOMMENDED_ROLE
from .thumbnails import CARD_SIZE, ThumbnailLoader, card_meta, compose_card, placeholder_for, placeholder_pixmap

SHOW_TYPES = ("show", "serie", "tv")
LIST_VIEWS = ("media", "seasons", "episodes", "streams", "person")

# Marqueur "ligne recommandée" + delegate mutualisés dans rows.py (grille streams).
_SKELETON_ROLE = Qt.ItemDataRole.UserRole + 2

# colonnes de la grille de streams masquables : index -> clé persistée
# (colonne 6 = rang caché, jamais masquable ; plus de colonne actions depuis 2026-12-16)
_STREAMS_COL_KEYS = {0: "title", 1: "episode", 2: "quality", 3: "size", 4: "seeders", 5: "source"}
_STREAMS_COL_LABELS = {0: "raw.col.title", 1: "raw.col.episode", 2: "raw.col.quality", 3: "raw.col.size", 4: "raw.col.seeds", 5: "raw.col.source"}


class _FetchWorker(QThread):
    """Fetch générique dans un thread (streams ~30 s : evite le gel de l'UI)."""

    done = Signal(object)
    failed = Signal(str)
    partial = Signal(list)  # resultats partiels NDJSON (streams au fur et a mesure)
    progress = Signal(int, int, list)  # done, total, waiting (providers)
    providers = Signal(object)  # events provider_result / providers_summary (patch daemon 0009)

    def __init__(self, fn: Callable, streaming: bool = False) -> None:
        super().__init__()
        self._fn = fn
        self._streaming = streaming
        self.cancelled = False

    def run(self) -> None:
        try:
            if self._streaming:
                result = self._fn(
                    progress_cb=lambda d, t, w: self.progress.emit(d, t, w),
                    streams_cb=lambda s: self.partial.emit(s),
                    providers_cb=lambda e: self.providers.emit(e),
                )
            else:
                result = self._fn()
            if not self.cancelled:
                self.done.emit(result)
        except Exception as exc:  # toute erreur -> failed (sinon l'UI reste bloquée sur "chargement")
            if not self.cancelled:
                self.failed.emit(str(exc))


class MediaDetailPage(QWidget):
    """Page detail pleine largeur avec pile de navigation : media / saisons / episodes / streams."""

    back_requested = Signal()  # retour a la liste des resultats (pile interne a un seul niveau)
    play_requested = Signal(object)  # emet un TorrentResult (stream choisi)
    enqueue_requested = Signal(object)  # meme stream, mais pour la file d'attente
    favorite_toggled = Signal(object)  # TorrentResult courant -> bascule favori dans la bibliothèque
    tracking_toggled = Signal(object)  # TorrentResult courant -> bascule suivi dans la bibliothèque
    person_requested = Signal(int)  # tmdb_id d'un membre du cast cliqué -> page personne

    def __init__(self, client: ElementumClient) -> None:
        super().__init__()
        self._graveyard: list = []  # workers annulés : ref gardée jusqu'à leur fin réelle
        self._cancel_event = threading.Event()  # annulation coopérative des recherches multi-query
        self.client = client
        self._stack: list[tuple[str, object]] = []  # (view_name, payload mis en cache)
        self._view = "empty"
        self._list_state = "idle"  # idle | loading | ready | error — indépendant de la vue (header visible pendant le chargement)
        self._worker: _FetchWorker | None = None
        self._detail_worker: _FetchWorker | None = None  # fetch fiche détaillée (movie/show) en parallèle des streams
        self._intent: tuple[str, Callable[[], object]] | None = None  # pour Reessayer
        self._trailer_key = ""  # cle YouTube de la bande-annonce courante ("" = pas de BA)
        self._poster_key = ""  # cle vignette courante du hero (poster:<tmdb_id> ou person:<id>)
        self._banner_key = ""  # cle backdrop courante (banner:<tmdb_id>) — gardes anti vignette tardive
        self._detail_media = None  # média pour lequel le fetch détail en vol a été lancé
        self.streams: list[TorrentResult] = []
        self.current_episode: tuple[int, int] | None = None  # (saison, episode) ouvert
        self._last_open: dict[int, float] = {}  # debounce par carte (id résultat -> timestamp)
        self.library = None  # Library renseignée par MainWindow (boutons favori/suivi)
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs")
        self.loader.loaded.connect(self._on_thumbnail)
        self.destroyed.connect(self.loader.stop)  # stoppe les fetchs de vignettes en vol au teardown
        self.destroyed.connect(self._stop_worker)  # jamais de QThread détruit en vol (abort natif)

        self.setObjectName("detailPage")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(12)

        from . import icons as ui_icons
        from .tokens import tokens as _tokens
        self._theme = "dark"

        # boutons d'action : ils vivent dans le hero (créé plus bas)
        self.back_btn = QPushButton(ui_icons.icon("arrow-left", 16, _tokens(self._theme)["text"]), "")
        self.back_btn.setObjectName("secondary")
        self.back_btn.setToolTip(tr("detail.back"))
        self.back_btn.setProperty("iconOnly", True)  # QSS : padding 0 pour les icones
        self.back_btn.setFixedSize(36, 36)  # icône carrée, en haut à gauche du hero
        self.back_btn.clicked.connect(self.back)
        self.fav_btn = QPushButton(ui_icons.icon("heart", 16, _tokens(self._theme)["text"]), "")
        self.fav_btn.setObjectName("secondary")
        self.fav_btn.setCheckable(True)
        self.fav_btn.setToolTip(tr("detail.favorite"))
        self.fav_btn.setProperty("iconOnly", True)  # QSS : padding 0 pour les icones
        self.fav_btn.setFixedSize(36, 36)  # F7 : bouton icone carre taille fixe
        self.fav_btn.toggled.connect(lambda _on: self._emit_library_signal(self.favorite_toggled))
        self.track_btn = QPushButton(ui_icons.icon("bookmark", 16, _tokens(self._theme)["text"]), "")
        self.track_btn.setObjectName("secondary")
        self.track_btn.setCheckable(True)
        self.track_btn.setToolTip(tr("detail.tracking"))
        self.track_btn.setProperty("iconOnly", True)
        self.track_btn.setFixedSize(36, 36)  # F7 : bouton icone carre taille fixe
        self.track_btn.toggled.connect(lambda _on: self._emit_library_signal(self.tracking_toggled))
        self.trailer_btn = QPushButton(ui_icons.icon("play", 16, _tokens(self._theme)["text"]), " " + tr("detail.trailer"))
        self.trailer_btn.setObjectName("secondary")
        self.trailer_btn.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)  # F7 : largeur auto
        self.trailer_btn.setVisible(False)
        self.trailer_btn.setToolTip(tr("detail.trailer.tip"))
        self.trailer_btn.clicked.connect(self._open_trailer)
        self.watched_btn = QPushButton(ui_icons.icon("check", 16, _tokens(self._theme)["text"]), "")
        self.watched_btn.setObjectName("secondary")
        self.watched_btn.setCheckable(True)
        self.watched_btn.setToolTip(tr("episode.ctx.mark_watched"))
        self.watched_btn.setProperty("iconOnly", True)
        self.watched_btn.setFixedSize(36, 36)  # F7 : bouton icone carre taille fixe
        self.watched_btn.toggled.connect(self._toggle_daemon_watched)
        self.lib_daemon_btn = QPushButton(ui_icons.icon("list", 16, _tokens(self._theme)["text"]), "")
        self.lib_daemon_btn.setObjectName("secondary")
        self.lib_daemon_btn.setCheckable(True)
        self.lib_daemon_btn.setToolTip(tr("detail.add_to_library"))
        self.lib_daemon_btn.setProperty("iconOnly", True)
        self.lib_daemon_btn.setFixedSize(36, 36)  # F7 : bouton icone carre taille fixe
        self.lib_daemon_btn.toggled.connect(self._toggle_daemon_library)
        self.breadcrumb = QLabel("")
        self.breadcrumb.setObjectName("breadcrumb")

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        content = QWidget()
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(12)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        # hero backdrop + scrim (340 px) : poster/titre/meta/chips/boutons par-dessus
        from .hero_banner import HeroBanner
        self.hero = HeroBanner()
        self.content_layout.addWidget(self.hero)
        self.hero.breadcrumb.setText("")
        self.breadcrumb = self.hero.breadcrumb  # alias utilisé par _render
        # bouton retour : icône seule à l'EXTRÊME GAUCHE du haut du hero, avant le fil
        # d'Ariane (pas dans la rangée d'actions du bas)
        self.hero.top_row.insertWidget(0, self.back_btn)
        # rangée d'actions du bas : stretch en tête pour grouper les icônes à droite avec
        # l'espacement fixe (sans stretch, l'espace restant se répartit entre les boutons)
        self.hero.actions_row.addStretch(1)
        for _btn in (self.fav_btn, self.track_btn, self.trailer_btn, self.watched_btn, self.lib_daemon_btn):
            self.hero.actions_row.addWidget(_btn)

        # poster + infos vivent dans le hero
        self.poster_label = self.hero.poster
        self.title_label = self.hero.title_label
        self.meta_label = self.hero.meta_label
        self.chips_widget = self.hero.chips_widget
        self.chips_row = self.hero.chips_row
        self.overview_label = self.hero.overview_label
        self.tagline_label = self.hero.tagline_label
        # casting en badges (un chip par acteur) rempli par _fill_cast
        self.cast_widget = self.hero.cast_widget
        self.cast_row = self.hero.cast_row

        # liste de contenu (seasons / episodes) — lignes riches, grande zone cliquable
        self.list_area = QListWidget()
        self.list_area.setObjectName("detailList")
        self.list_area.setDragDropMode(QListWidget.DragDropMode.NoDragDrop)  # les lignes ne se deplacent pas
        self.list_area.setMinimumHeight(280)
        self.list_area.itemClicked.connect(self._on_item_clicked)
        self.list_area.itemActivated.connect(self._on_item_clicked)  # Entrée clavier
        self.list_area.itemDoubleClicked.connect(self._on_item_clicked)
        self.list_area.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_area.customContextMenuRequested.connect(self._on_list_context_menu)
        self.content_layout.addWidget(self.list_area, 1)

        # streams : table triable (titre, episode, qualite, taille, seeders, source)
        # + colonne rang cachee (colonne 6 = ordre de pertinence renvoye par le client, tri initial)
        self.streams_table = QTableWidget(0, 7)
        self.streams_table.setObjectName("streamsTable")
        self.streams_table.setHorizontalHeaderLabels(
            [tr("raw.col.title"), tr("raw.col.episode"), tr("raw.col.quality"), tr("raw.col.size"), tr("raw.col.seeds"), tr("raw.col.source"), ""]
        )
        self.streams_table.setColumnHidden(6, True)  # rang (tri pertinence)
        # F7 : chaque header aligne comme ses cellules (texte a gauche, chiffres a droite)
        for _col in range(self.streams_table.columnCount()):
            _hitem = self.streams_table.horizontalHeaderItem(_col)
            if _hitem is not None:
                _hitem.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter if _col in (3, 4)  # Taille, Seeds
                    else Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                )
        self.streams_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.streams_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.streams_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.streams_table.setAlternatingRowColors(True)
        self.streams_table.verticalHeader().setVisible(False)
        self.streams_table.setSortingEnabled(True)
        self.streams_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 3, 4, 5):
            self.streams_table.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        # qualité (chip avec padding) en largeur fixe pour éviter le rognage
        self.streams_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.streams_table.setColumnWidth(2, 96)
        self.streams_table.cellActivated.connect(self._on_stream_activated)
        self.streams_table.setItemDelegate(RecommendedRowDelegate(self.streams_table))
        self._streams_sort_col = 6  # tri par défaut = pertinence (rang)
        self.streams_table.horizontalHeader().sortIndicatorChanged.connect(self._on_streams_sort_changed)
        self.streams_table.horizontalHeader().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.streams_table.horizontalHeader().customContextMenuRequested.connect(self._on_streams_header_menu)
        self._apply_streams_columns(load_settings().streams_columns)
        self.streams_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.streams_table.customContextMenuRequested.connect(self._on_streams_context_menu)
        self.streams_table.setVisible(False)
        # chips de filtres rapides au-dessus de la table (qualité + seeders)
        self.streams_filters = QWidget()
        self.streams_filters.setObjectName("streamsFilters")
        sf = QHBoxLayout(self.streams_filters)
        sf.setContentsMargins(0, 0, 0, 0)
        sf.setSpacing(8)
        self._quality_filter = ""
        self._quality_chips: dict[str, QPushButton] = {}
        for label, q in ((tr("filter.quality.all"), ""), ("4K", "4k"), ("1080p", "1080p"), ("720p", "720p")):
            b = QPushButton(label)
            b.setObjectName("chipSoft")
            b.setCheckable(True)
            b.clicked.connect(lambda _c, q=q: self._set_quality_filter(q))
            sf.addWidget(b)
            self._quality_chips[q] = b
        self._quality_chips[""].setChecked(True)
        self.seeds_chip = QPushButton(tr("streams.chip.seeds"))
        self.seeds_chip.setObjectName("chipSoft")
        self.seeds_chip.setCheckable(True)
        self.seeds_chip.clicked.connect(lambda _c: self._render_streams_table())
        sf.addWidget(self.seeds_chip)
        # filtres combinables (lot B) : texte, exclure, taille, multi-sources
        self.filter_input = QLineEdit()
        self.filter_input.setObjectName("filterInput")
        self.filter_input.setPlaceholderText(tr("streams.filter.placeholder"))
        self.filter_input.setClearButtonEnabled(True)
        self.filter_input.textChanged.connect(lambda _t: self._render_streams_table())
        sf.addWidget(self.filter_input)
        self.exclude_input = QLineEdit()
        self.exclude_input.setObjectName("filterExclude")
        self.exclude_input.setPlaceholderText(tr("streams.filter.exclude"))
        self.exclude_input.setClearButtonEnabled(True)
        self.exclude_input.textChanged.connect(lambda _t: self._render_streams_table())
        sf.addWidget(self.exclude_input)
        from .rows import SIZE_BUCKETS
        self.size_combo = QComboBox()
        self.size_combo.setObjectName("filterSize")
        self.size_combo.addItem(tr("streams.filter.size"), "")
        for b in SIZE_BUCKETS:
            self.size_combo.addItem(b, b)
        self.size_combo.currentIndexChanged.connect(lambda _i: self._render_streams_table())
        sf.addWidget(self.size_combo)
        self.providers_combo = QComboBox()
        self.providers_combo.setObjectName("filterProviders")
        self.providers_combo.setEditable(True)
        self.providers_combo.lineEdit().setReadOnly(True)
        self._providers_model = QStandardItemModel(self.providers_combo)
        self.providers_combo.setModel(self._providers_model)
        self._providers_model.itemChanged.connect(lambda _it: self._on_provider_toggled())
        sf.addWidget(self.providers_combo)
        sf.addStretch(1)
        self.streams_filters.setVisible(False)
        self.content_layout.addWidget(self.streams_filters)
        self.content_layout.addWidget(self.streams_table, 1)
        # état vide de la grille de streams (lot B) : N sources indisponibles + Réessayer
        self.streams_empty = QLabel("")
        self.streams_empty.setObjectName("empty")
        self.streams_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.streams_empty.setVisible(False)
        self.content_layout.addWidget(self.streams_empty)
        self.streams_retry_btn = QPushButton(tr("streams.retry"))
        self.streams_retry_btn.setObjectName("secondary")
        self.streams_retry_btn.setVisible(False)
        self.streams_retry_btn.clicked.connect(self._on_streams_retry)
        retry_row = QHBoxLayout()
        retry_row.addStretch(1)
        retry_row.addWidget(self.streams_retry_btn)
        retry_row.addStretch(1)
        self.content_layout.addLayout(retry_row)

        # etats loading / error — progressbar indeterminee dans la zone liste
        self.loading_label = QLabel(tr("panel.loading"))
        self.loading_label.setObjectName("subtitle")
        self.loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.content_layout.addWidget(self.loading_label)
        self.list_progress = QProgressBar()
        self.list_progress.setObjectName("searchProgress")
        self.list_progress.setRange(0, 0)  # indeterminee : le daemon ne renvoie pas de progression
        self.list_progress.setFixedWidth(320)
        self.list_progress.setVisible(False)
        progress_row = QHBoxLayout()
        progress_row.addStretch(1)
        progress_row.addWidget(self.list_progress)
        progress_row.addStretch(1)
        self.content_layout.addLayout(progress_row)
        self.error_label = QLabel("")
        self.error_label.setObjectName("subtitle")
        self.error_label.setWordWrap(True)
        self.content_layout.addWidget(self.error_label)
        self.retry_btn = QPushButton(tr("panel.retry"))
        self.retry_btn.setObjectName("secondary")
        self.retry_btn.clicked.connect(self._retry)
        self.content_layout.addWidget(self.retry_btn)
        self.no_streams_label = QLabel(tr("detail.no_streams"))
        self.no_streams_label.setObjectName("emptyHint")
        self.no_streams_label.setWordWrap(True)
        self.content_layout.addWidget(self.no_streams_label)
        # PAS de stretch final ici : il absorberait la hauteur et la table/liste
        # resteraient tassées en bas (2 lignes visibles). Les widgets liste/table
        # ont stretch 1 et une hauteur minimale.
        self.list_area.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.streams_table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.streams_table.setMinimumHeight(320)

        # page personne : grille de cartes (filmographie) — masquée hors vue "person"
        self.person_grid = CardGrid()
        self.person_grid.setObjectName("cardGrid")
        self.person_grid.set_grid_mode(True)  # grille pleine largeur, colonnes explicites (2026-12-14)
        self.person_grid.set_card_icon_fn(self._person_card_icon)  # hover : overlay + meta
        self.person_grid.card_size_changed.connect(self._refit_person_cards)
        self.person_grid.clicked.connect(self._on_person_card_clicked)
        self.person_grid.itemActivated.connect(self._on_person_card_clicked)
        self.person_grid.setVisible(False)
        self.content_layout.addWidget(self.person_grid, 1)
        self._person_thumb_items: dict[str, object] = {}  # cle vignette -> item

        self.placeholder = QLabel(tr("panel.empty"))
        self.placeholder.setObjectName("placeholder")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.placeholder)

        self._render()

    @property
    def view(self) -> str:
        return self._view

    # --- navigation publique -------------------------------------------------

    def show_media(self, result: TorrentResult, preserve_history: bool = False) -> None:
        """Point d'entree : fiche du média, puis saisons (série) ou streams (film).
        preserve_history=True (filmographie d'un acteur) : le média est empilé par-dessus
        la page personne au lieu de réinitialiser la pile de navigation."""
        self._stop_worker()
        if preserve_history and self._stack:
            self._stack.append(("media", result))
        else:
            self._stack = [("media", result)]
        self._intent = None
        self.current_episode = None
        self.streams = []  # reset au changement de fiche (les partiels NDJSON re-peuplent)
        self._reset_stream_filters()  # les filtres ne fuient pas d'une fiche à l'autre
        self._excluded_sources = set()  # sources exclues via le menu contextuel (lot B)
        self.streams_table.setRowCount(0)  # plus de lignes fantômes de la fiche précédente
        # reset synchrone : la fiche courante s'affiche TOUT DE SUITE avec son propre
        # header, même si la précédente était encore en chargement (avant :
        # _list_state=="loading" -> _render() retournait tôt -> header fantôme)
        self._list_state = "ready"
        self._set_view("media")
        self._set_media_hero(result)
        self._update_library_buttons(result)
        self._update_watched_button()
        self._update_daemon_library_button()
        tmdb_id = int(result.extra.get("tmdb_id") or 0) if isinstance(result.extra, dict) else 0
        if result.media_type in SHOW_TYPES:
            if isinstance(result.extra, dict) and result.extra.get("anime") and tmdb_id == 0:
                # anime sans fiche TMDB : saisons synthetiques depuis AniList (episodes_count)
                self._show_anime_seasons(int(result.extra.get("episodes_count") or 0))
            else:
                self._start_fetch("seasons", lambda: self._fetch_show_details(tmdb_id))
        else:
            # streams en NDJSON (patch daemon) : affichage au fur et a mesure des providers
            # (branche film : streams_progressive délègue à search_movies_progressive —
            # multi-query + route native /api/movies/{id}/streams, voir daemon/client.py)
            self._start_fetch(
                "streams",
                lambda progress_cb=None, streams_cb=None, providers_cb=None: self.client.streams_progressive(
                    tmdb_id, "movie", title=result.title, progress_cb=progress_cb, streams_cb=streams_cb,
                    providers_cb=providers_cb,
                ),
                streaming=True,
            )
            if tmdb_id:
                # fiche film (runtime, tagline, cast, videos...) : enrichit le header en parallèle
                self._start_detail_fetch(lambda: self.client.movie(tmdb_id))

    def _set_media_hero(self, result: TorrentResult) -> None:
        """Titre, métadonnées, poster/backdrop du média (aussi restauré au retour d'une page acteur)."""
        extra = dict(result.extra) if isinstance(result.extra, dict) else {}
        extra.setdefault("media_type", result.media_type)
        self.title_label.setText(result.title)
        self._populate_header(extra)
        tmdb_id = int(extra.get("tmdb_id") or 0)
        poster = extra.get("poster") or extra.get("image")
        backdrop = extra.get("backdrop")
        if tmdb_id:
            self._poster_key = f"poster:{tmdb_id}"
            self._banner_key = f"banner:{tmdb_id}"
        else:
            # pas de tmdb_id (anime AniList) : clé au titre, sinon toutes les fiches sans id
            # partageraient la même vignette via le cache disque (poster:0)
            self._poster_key = f"poster:0:{result.title}"
            self._banner_key = f"banner:0:{result.title}"
        # reset placeholder AVANT les requêtes : un hit cache disque émet en synchrone
        # et ne doit pas être écrasé par ce reset (sinon la 2e visite n'affiche que le placeholder)
        self.hero.set_backdrop(None)
        self.hero.set_poster(placeholder_for(result.title, self.poster_label.size(), theme=self._theme))
        self.loader.request(self._poster_key, poster, result.title)
        self.loader.request(self._banner_key, backdrop, result.title, initials=False)  # N1 : backdrop sans initiales

    def show_person(self, tmdb_id: int) -> None:
        """Page personne : fiche (nom, bio, naissance) + filmographie en cartes.
        Le résultat est empilé comme vue "person" ; back() revient à la fiche média."""
        self._stop_worker()
        self._intent = None
        self._poster_key = f"person:{int(tmdb_id)}"
        self._banner_key = ""  # plus de backdrop sur la page personne
        self._start_fetch("person", lambda: {
            "person": self.client.person(int(tmdb_id)),
            "credits": self.client.person_credits(int(tmdb_id)),
        })

    def _claim_open(self, key: int, delay: float = 0.5) -> bool:
        """Debounce : un double-clic émet 2-3 signaux (clicked x2 + activated) -> 1 ouverture."""
        now = time.monotonic()
        if now - self._last_open.get(key, 0.0) < delay:
            return False
        self._last_open[key] = now
        return True

    def _on_person_card_clicked(self) -> None:
        item = self.person_grid.currentItem()
        if item is None:
            return
        r = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(r, TorrentResult):
            # débounce PAR CARTE : deux activations rapprochées de la même carte n'ouvrent
            # qu'une fiche, mais deux cartes différentes restent ouvrables à 500 ms d'intervalle
            if not self._claim_open(id(r)):
                return
            # la fiche ouverte depuis la filmographie conserve le chemin qui y mène
            self.show_media(r, preserve_history=True)

    def _current_media_index(self) -> int:
        """Index du dernier média empilé (le média courant), ou -1."""
        for index in range(len(self._stack) - 1, -1, -1):
            name, payload = self._stack[index]
            if name == "media" and isinstance(payload, TorrentResult):
                return index
        return -1

    def _anime_fallback_media(self):
        """TorrentResult anime courant sans tmdb_id, ou None."""
        media = self._media_result()
        if not isinstance(media, TorrentResult) or self._tmdb_id():
            return None
        extra = media.extra if isinstance(media.extra, dict) else {}
        return media if extra.get("anime") else None

    def _show_anime_seasons(self, count: int) -> None:
        """Anime sans fiche TMDB : une saison synthetique de `count` episodes."""
        payload = {"seasons": [{
            "season_number": 1,
            "name": tr("anime.no_tmdb"),
            "episode_count": max(1, int(count)),
        }]}
        self._stack.append(("seasons", payload))
        self._set_list_state("ready")
        self._set_view("seasons")

    def open_season(self, season_number: int) -> None:
        """Saison -> liste des épisodes."""
        tmdb_id = self._tmdb_id()
        anime = self._anime_fallback_media()
        if anime is not None:
            count = int((anime.extra or {}).get("episodes_count") or 0)
            # season_number dans le payload : sinon les clics/menus retombaient sur S00 (constat #8)
            payload = {"season_number": int(season_number), "episodes": [
                {"episode_number": i, "name": tr("detail.episode_n").format(n=i), "overview": "", "air_date": ""}
                for i in range(1, max(1, count) + 1)
            ]}
            self._stack.append(("episodes", payload))
            self._set_list_state("ready")
            self._set_view("episodes")
            return
        self._start_fetch("episodes", lambda: self.client.season(tmdb_id, int(season_number)))

    def _fetch_show_details(self, tmdb_id: int) -> dict:
        """Fiche serie + titre anglais (lang=en) : les trackers indexent le titre
        original/anglais, pas le titre localise. Le titre EN est stocke dans le
        payload ('title_english') pour les requetes de recherche d'episodes."""
        data = self.client.show(tmdb_id)
        if isinstance(data, dict):
            try:
                en = self.client.show(tmdb_id, lang="en")
                if isinstance(en, dict) and en.get("title"):
                    data.setdefault("title_english", en["title"])
            except DaemonError:
                pass
        return data

    def _episode_search_params(self, season: int, episode: int) -> tuple[list[str], int | None]:
        """(titres alternatifs, numéro absolu) pour la recherche multi-queries d'un épisode."""
        from ..episode_queries import absolute_episode_number, alt_titles_for

        seasons = None
        root = self._media_result()
        show_detail = None
        media_index = self._current_media_index()
        for name, payload in self._stack[max(0, media_index):]:
            if name == "seasons" and isinstance(payload, dict):
                show_detail = payload
                seasons = payload.get("seasons") or []
        primary = (root.title or "") if root is not None else ""
        # Titres alternatifs : AniList (title_english/title_native dans l'extra du média)
        # ET fiche TMDB (original_title natif, title_english via lang=en) : les items
        # de recherche TMDB n'ont que le titre localisé, que les trackers n'indexent pas.
        alt = alt_titles_for(primary, root.extra if root is not None else None, show_detail)

        if seasons:
            absolute = absolute_episode_number(seasons, season, episode)
        else:
            absolute = episode  # anime mono-saison synthétique : l'absolu = l'épisode
        return alt, absolute

    def _absolute_episode(self) -> int | None:
        """Numéro absolu de l'épisode courant (numérotation anime), ou None."""
        if self.current_episode is None:
            return None
        season, ep = self.current_episode
        _alt, absolute = self._episode_search_params(season, ep)
        return absolute

    def _season_context(self, season: int) -> tuple[int | None, int | None]:
        """(last_season, episode_count de la saison demandee) depuis la fiche TMDB.
        Sert au filtre de pertinence (ex: 'Final Season' != saison demandee)."""
        seasons = None
        media_index = self._current_media_index()
        for name, payload in self._stack[max(0, media_index):]:
            if name == "seasons" and isinstance(payload, dict):
                seasons = payload.get("seasons") or []
        last = None
        count = None
        for s in seasons or []:
            try:
                sn = int(s.get("season_number") or 0)
                ec = int(s.get("episode_count") or 0)
            except (TypeError, ValueError):
                continue
            if sn > 0:
                last = sn if last is None else max(last, sn)
            if sn == season:
                count = ec
        return last, count

    def open_episode(self, season: int, episode: int) -> None:
        """Épisode -> streams via recherches multiples en parallèle (SxxEyy d'abord,
        puis variantes, numéro absolu, titres alternatifs — voir episode_queries)."""
        self.current_episode = (int(season), int(episode))
        title = self.current_title()
        alt_titles, absolute = self._episode_search_params(int(season), int(episode))
        last_season, season_episode_count = self._season_context(int(season))
        self._start_fetch(
            "streams",
            lambda progress_cb=None, streams_cb=None, providers_cb=None: self.client.streams_progressive_multi(
                title, int(season), int(episode), alt_titles=alt_titles, absolute=absolute,
                progress_cb=progress_cb, streams_cb=streams_cb, cancel_event=self._cancel_event,
                last_season=last_season, season_episode_count=season_episode_count,
                anime=self._is_anime(), providers_cb=providers_cb,
            ),
            streaming=True,
        )

    def _is_anime(self) -> bool:
        """True si l'oeuvre courante est un anime : fallback AniList OU genre
        Animation (TMDB id 16) — les deux utilisent la numérotation absolue."""
        if self._anime_fallback_media() is not None:
            return True
        media = self._media_result()
        if not isinstance(media, TorrentResult):
            return False
        for g in (media.extra or {}).get("genres") or []:
            if isinstance(g, dict) and int(g.get("id") or 0) == 16:
                return True
            if isinstance(g, str) and g.strip().lower() == "animation":
                return True
        return False

    def set_theme(self, theme: str) -> None:
        """Recrée les icônes du header avec la couleur du thème courant."""
        from . import icons as ui_icons
        from .tokens import tokens as _tokens

        self._theme = theme
        self.loader.set_theme(theme)
        self.hero.set_theme(theme)
        color = _tokens(theme)["text"]
        self.back_btn.setIcon(ui_icons.icon("arrow-left", 16, color))
        self.fav_btn.setIcon(ui_icons.icon("heart", 16, color))
        self.track_btn.setIcon(ui_icons.icon("bookmark", 16, color))

    def current_title(self) -> str:
        """Titre du média courant (dernier média empilé, pas forcément la racine)."""
        media = self._media_result()
        return media.title if isinstance(media, TorrentResult) else ""

    def next_episode(self) -> tuple[int, int] | None:
        """(saison, episode) suivant dans la saison en cours, ou None (dernier épisode)."""
        if self.current_episode is None:
            return None
        season, ep = self.current_episode
        for name, payload in reversed(self._stack):
            if name == "episodes" and isinstance(payload, dict):
                numbers = [int(e.get("episode_number") or 0) for e in payload.get("episodes") or []]
                if ep in numbers:
                    idx = numbers.index(ep)
                    if idx + 1 < len(numbers):
                        return season, numbers[idx + 1]
                return None
        return None

    def back(self) -> None:
        """Depile la vue precedente, ou revient aux resultats si on est a la racine.

        La racine 'media' n'est pas un niveau de navigation (elle n'affiche que le
        header) : retour direct aux resultats depuis sa fille (streams film, saisons serie).
        Un fetch en vol (_intent) est annulé sans dépiler : la vue affichée n'a pas
        encore été empilée, c'est le dernier niveau terminé qui est restauré.
        """
        media_index = self._current_media_index()
        if self._intent is not None:
            # navigation en cours de chargement : on l'annule et on restaure la
            # dernière vue terminée (jamais back_requested depuis une fiche chargée)
            self._stop_worker()
            self._intent = None
            self._set_list_state("ready")
            if len(self._stack) == media_index + 1 and media_index >= 0:
                # le média courant vient d'être ouvert, son 1er niveau charge :
                # retour au média précédent s'il existe, sinon aux résultats
                if media_index > 0:
                    del self._stack[media_index:]
                    self._restore_current_hero()
                    self._set_view(self._stack[-1][0])
                else:
                    self.back_requested.emit()
            elif self._stack:
                self._restore_current_hero()
                self._set_view(self._stack[-1][0])
            else:
                self.back_requested.emit()
            return
        if self._stack and self._stack[-1][0] == "person":
            # retour de la page personne -> vue précédente (streams/saisons/media), pas les résultats
            self._stop_worker()
            self._stack.pop()
            self._set_list_state("ready")
            self._restore_current_hero()
            self._set_view(self._stack[-1][0] if self._stack else "empty")
            return
        if media_index < 0:
            self._stop_worker()  # ne laisse pas tourner une recherche de streams en arrière-plan
            self.back_requested.emit()
            return
        if len(self._stack) <= media_index + 2:
            # on est sur le 1er niveau du média courant : retour au média précédent
            # (filmographie) ou aux résultats si c'est la racine
            self._stop_worker()
            if media_index > 0:
                del self._stack[media_index:]
                self._set_list_state("ready")
                self._restore_current_hero()
                self._set_view(self._stack[-1][0])
            else:
                self.back_requested.emit()
            return
        self._stop_worker()
        self._stack.pop()
        self._set_list_state("ready")
        self._restore_current_hero()
        self._set_view(self._stack[-1][0])

    def _restore_current_hero(self) -> None:
        """Re-rend le hero (titre/meta/poster) du média courant après un retour,
        notamment depuis une page personne qui a remplacé le header."""
        if self._stack and self._stack[-1][0] == "person":
            return
        media = self._media_result()
        if isinstance(media, TorrentResult):
            self._set_media_hero(media)
            self._update_library_buttons(media)
            self._update_watched_button()
            self._update_daemon_library_button()

    # --- fetch en thread -----------------------------------------------------

    def _start_fetch(self, view_name: str, fn: Callable, streaming: bool = False) -> None:
        self._stop_worker()
        self._intent = (view_name, fn)
        self._set_list_state("loading")  # le header reste visible, seule la zone liste charge
        # la vue passe tout de suite : les resultats partiels NDJSON (streams)
        # s'affichent pendant la recherche au lieu d'un « Chargement… » aveugle
        self._set_view(view_name)
        worker = _FetchWorker(fn, streaming=streaming)
        worker.done.connect(self._on_fetch_done)
        worker.failed.connect(self._on_fetch_failed)
        self._provider_status = {}  # id -> status (ok/empty/timeout), remis à zéro à chaque fetch
        self._loading_base = ""
        if streaming:
            worker.partial.connect(self._on_partial)
            worker.progress.connect(self._on_progress)
            worker.providers.connect(self._on_providers)
        self._worker = worker
        worker.start()

    def _stop_worker(self) -> None:
        """Annule coopérativement un éventuel worker en cours (jamais terminate())."""
        from .workers import cancel_worker

        self._cancel_event.set()  # stoppe aussi les émissions des threads internes multi-query
        worker, self._worker = self._worker, None
        cancel_worker(worker, self._graveyard)
        cancel_worker(self._detail_worker, self._graveyard)  # fetch fiche détaillée aussi
        self._detail_worker = None
        self._cancel_event = threading.Event()  # nouvel event pour la prochaine recherche

    def _start_detail_fetch(self, fn: Callable, on_failed: Callable | None = None) -> None:
        """Fetch de la fiche détaillée (movie/show) en parallèle : n'affecte que le
        header (tagline, cast, vidéos...), jamais la vue courante (streams/seasons).

        `on_failed(msg)` (mutations vu/bibliothèque) : appelé si la requête échoue,
        pour restaurer l'état local au lieu d'une mise à jour optimiste fantôme."""

        from .workers import cancel_worker

        cancel_worker(self._detail_worker, self._graveyard)
        self._detail_media = self._media_result()  # identité pour la garde anti-fantôme
        worker = _FetchWorker(fn)
        worker.done.connect(self._on_media_detail_done)
        worker.failed.connect(on_failed if on_failed is not None else (lambda _msg: None))
        self._detail_worker = worker
        worker.start()

    def _on_media_detail_done(self, detail: object) -> None:
        """Fusionne la fiche détaillée dans l'extra du média courant, puis re-rend le header."""
        from .workers import cancel_worker

        cancel_worker(self._detail_worker, self._graveyard)
        self._detail_worker = None
        if not isinstance(detail, dict):
            return
        media = self._media_result()
        if not isinstance(media, TorrentResult):
            return
        if media is not self._detail_media:
            return  # la fiche a changé depuis le lancement du fetch : détail tardif ignoré
        extra = dict(media.extra) if isinstance(media.extra, dict) else {}
        for k in ("tagline", "runtime", "release_date", "cast", "crew", "videos", "images",
                  "external_ids", "genres", "status", "number_of_seasons", "episode_runtime",
                  "number_of_episodes", "overview", "rating", "year"):
            if detail.get(k) not in (None, "", []):
                extra[k] = detail.get(k)
        media.extra = extra
        self._populate_header(extra)
        self._update_watched_button()  # reflète extra.watched renvoyé par le daemon
        self._update_daemon_library_button()  # reflète extra.in_library

    def _open_trailer(self) -> None:
        """Ouvre la bande-annonce YouTube dans le navigateur."""
        if not self._trailer_key:
            return
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl(f"https://www.youtube.com/watch?v={self._trailer_key}"))

    def _on_cast_link(self, href: str) -> None:
        if href.startswith("person:"):
            try:
                self.person_requested.emit(int(href.split(":", 1)[1]))
            except ValueError:
                pass

    def _on_fetch_done(self, payload: object) -> None:
        if self._intent is None:
            return
        view_name, _ = self._intent
        if view_name == "streams":
            # le niveau 'streams' embarque l'épisode ouvert : back() le restaure
            # (sinon 'Réessayer' repartait sur la branche film, constat revue kimi)
            payload = {"results": list(payload or []), "episode": self.current_episode}
        self._stack.append((view_name, payload))
        self._intent = None
        self._set_list_state("ready")
        self._set_view(view_name)

    def _on_fetch_failed(self, message: str) -> None:
        self.error_label.setText(message)
        self._set_list_state("error")  # le header reste visible, l'erreur est dans la zone liste

    def _on_partial(self, streams: list) -> None:
        """Resultats partiels NDJSON : la table se re-affiche au fur et a mesure."""
        if self._intent is not None and self._intent[0] == "streams":
            self.streams = list(streams)
            self._render_streams_table()
            self._render()  # visibilite : la table apparait des le 1er partiel

    def _on_progress(self, done: int, total: int, waiting: list) -> None:
        """Progression de la recherche providers : barre determinee + libelle."""
        self.list_progress.setRange(0, max(1, total))
        self.list_progress.setValue(done)
        self._loading_base = tr("detail.searching").format(done=done, total=total, n=len(waiting))
        self._apply_loading_text()

    def _on_providers(self, evt: dict) -> None:
        """Télémétrie provider (patch daemon 0009) : status ok/empty/timeout par
        provider — permet de distinguer '0 résultat' d'une source bloquée/indisponible."""
        if not isinstance(evt, dict):
            return
        if evt.get("type") == "provider_result" and evt.get("id"):
            self._provider_status[evt["id"]] = evt.get("status")
            try:  # compteur d'échecs -> auto-désactivation au seuil (policy providers)
                from ..providers.policy import record_provider_failure

                record_provider_failure(evt["id"], evt.get("status") or "")
            except Exception:
                pass
            self._apply_loading_text()

    def _apply_loading_text(self) -> None:
        text = self._loading_base
        failed = sum(1 for s in self._provider_status.values() if s == "timeout")
        if failed:
            text += tr_plural("detail.providers_failed", failed, n=failed)
        self.loading_label.setText(text)

    def _retry(self) -> None:
        """Reessayer relance le fetch de la vue courante."""
        if self._intent is not None:
            view_name, fn = self._intent
            self._start_fetch(view_name, fn)

    def _set_list_state(self, state: str) -> None:
        self._list_state = state
        self._render()

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None or self._view == "empty" or not self._stack:
            return
        from .thumbnails import rounded_pixmap

        if key.startswith("poster:"):
            if key != self._poster_key:
                return  # vignette tardive d'une fiche précédente : ignorée
            from .hero_banner import POSTER_W, POSTER_H
            self.hero.set_poster(rounded_pixmap(pix, POSTER_W, POSTER_H, 10))
        elif key.startswith("person:"):
            if key != self._poster_key:
                return
            from .hero_banner import POSTER_W, POSTER_H
            self.hero.set_poster(rounded_pixmap(pix, POSTER_W, POSTER_H, 10))
        elif key.startswith("banner:"):
            if key != self._banner_key:
                return
            self.hero.set_backdrop(pix)
        else:
            # vignette de la grille filmographie (page personne)
            item = self._person_thumb_items.get(key)
            if item is not None:
                self._person_card_icon(item)

    def _refit_person_cards(self, size) -> None:
        """Cards dynamiques (2026-12-13) : nouvelle taille -> sizeHint + recomposition de la filmographie."""
        hint = size + QSize(4, 4)
        for item in list(self._person_thumb_items.values()):
            item.setSizeHint(hint)
            self._person_card_icon(item)

    def _person_card_icon(self, item, hover: bool = False) -> None:
        """Icône d'une card de la filmographie (page personne), repos ou hover
        (overlay + ligne meta). Sert au rendu, aux vignettes et au survol."""
        r = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(r, TorrentResult):
            return
        pix = self.loader.get(r.title) or placeholder_pixmap(r.title, theme=self._theme)
        item.setIcon(compose_card(pix, r.title, r.quality, theme=self._theme,
                                  hover=hover, meta=card_meta(r)))

    # --- rendu ---------------------------------------------------------------

    def _emit_library_signal(self, signal) -> None:
        """Émet le TorrentResult courant de la fiche vers MainWindow."""
        for name, payload in reversed(self._stack):
            if name == "media" and isinstance(payload, TorrentResult):
                signal.emit(payload)
                return

    def _update_library_buttons(self, result: TorrentResult) -> None:
        """Reflecte l'état favori/suivi de l'œuvre dans les boutons du header."""
        lib = self.library
        from ..library import work_key_of
        extra = result.extra if isinstance(result.extra, dict) else {}
        tmdb_id = int(extra.get("tmdb_id") or 0)
        anilist_id = int(extra.get("anilist_id") or 0)
        # cle = media_key TMDB/AniList, ou local:<uri> pour un torrent brut : boutons actifs dans les deux cas
        if not result.uri and not tmdb_id and not anilist_id:
            key = ""
        else:
            key = work_key_of(result)
        if lib is None or not key:
            self.fav_btn.setEnabled(False)
            self.track_btn.setEnabled(False)
            self.fav_btn.setChecked(False)
            self.track_btn.setChecked(False)
            self.hero.set_lib_badge("")
            return
        self.fav_btn.setEnabled(True)
        self.track_btn.setEnabled(True)
        self.fav_btn.blockSignals(True)
        self.track_btn.blockSignals(True)
        self.fav_btn.setChecked(lib.is_favorite_key(key))
        self.track_btn.setChecked(lib.is_tracking(key))
        self.fav_btn.blockSignals(False)
        self.track_btn.blockSignals(False)
        # badge « dans ma bibliothèque » dans le hero
        parts = []
        if lib.is_favorite_key(key):
            parts.append(tr("detail.favorite"))
        if lib.is_tracking(key):
            parts.append(tr("detail.tracking"))
        prog = lib.data["works"].get(key, {}).get("last_progress")
        if prog is not None and 0.02 <= float(prog) < 0.98:
            parts.append(tr("detail.lib_badge.ongoing").format(pct=int(round(float(prog) * 100))))
        self.hero.set_lib_badge(" · ".join(parts))  # badge caché si vide (N2)

    def _tmdb_id(self) -> int:
        media = self._media_result()
        if isinstance(media, TorrentResult) and isinstance(media.extra, dict):
            return int(media.extra.get("tmdb_id") or 0)
        return 0

    def _media_result(self):
        """Dernier média de la pile (le média courant), pas forcément la racine."""
        index = self._current_media_index()
        return self._stack[index][1] if index >= 0 else None

    def _update_watched_button(self) -> None:
        """Bouton « vu » du hero : reflète extra.watched (état daemon), actif si tmdb_id."""
        media = self._media_result()
        extra = media.extra if isinstance(media, TorrentResult) and isinstance(media.extra, dict) else {}
        self.watched_btn.setEnabled(bool(int(extra.get("tmdb_id") or 0)))
        self.watched_btn.blockSignals(True)
        self.watched_btn.setChecked(bool(extra.get("watched")))
        self.watched_btn.blockSignals(False)

    def _toggle_daemon_watched(self, on: bool) -> None:
        """Marque le média courant vu/non vu côté daemon (POST/DELETE /api/watched/{kind})."""
        media = self._media_result()
        if not isinstance(media, TorrentResult):
            return
        extra = media.extra if isinstance(media.extra, dict) else {}
        tmdb_id = int(extra.get("tmdb_id") or 0)
        if not tmdb_id:
            return
        kind = "show" if media.media_type in SHOW_TYPES else "movie"
        fn = (lambda: self.client.mark_watched(kind, tmdb_id)) if on else (lambda: self.client.mark_unwatched(kind, tmdb_id))
        prev = bool(extra.get("watched"))

        def rollback(msg, _prev=prev, _extra=extra, _media=media):
            _extra["watched"] = _prev  # la requête a échoué : on restaure l'ancien état
            _media.extra = _extra
            self._update_watched_button()
            self.notify(tr("toast.action_failed").format(message=msg), "error")

        self._start_detail_fetch(fn, on_failed=rollback)  # appel court, en thread
        extra["watched"] = bool(on)  # optimiste ; restauré par rollback si échec (constat #19)
        media.extra = extra
        self._update_watched_button()

    def _update_daemon_library_button(self) -> None:
        """Bouton bibliothèque daemon du hero : reflète extra.in_library, actif si tmdb_id."""
        media = self._media_result()
        extra = media.extra if isinstance(media, TorrentResult) and isinstance(media.extra, dict) else {}
        tmdb_id = int(extra.get("tmdb_id") or 0)
        self.lib_daemon_btn.setEnabled(bool(tmdb_id))
        in_lib = bool(extra.get("in_library"))
        self.lib_daemon_btn.blockSignals(True)
        self.lib_daemon_btn.setChecked(in_lib)
        self.lib_daemon_btn.setToolTip(tr("detail.remove_from_library") if in_lib else tr("detail.add_to_library"))
        self.lib_daemon_btn.blockSignals(False)

    def _toggle_daemon_library(self, on: bool) -> None:
        """Ajoute/retire le média de la bibliothèque Elementum (POST/DELETE /api/library/{kind}/{id})."""
        media = self._media_result()
        if not isinstance(media, TorrentResult):
            return
        extra = media.extra if isinstance(media.extra, dict) else {}
        tmdb_id = int(extra.get("tmdb_id") or 0)
        if not tmdb_id:
            return
        kind = "shows" if media.media_type in SHOW_TYPES else "movies"
        fn = (lambda: self.client.library_add(kind, tmdb_id)) if on else (lambda: self.client.library_remove(kind, tmdb_id))
        prev = bool(extra.get("in_library"))

        def rollback(msg, _prev=prev, _extra=extra, _media=media):
            _extra["in_library"] = _prev
            _media.extra = _extra
            self._update_daemon_library_button()
            self.notify(tr("toast.action_failed").format(message=msg), "error")

        self._start_detail_fetch(fn, on_failed=rollback)  # appel court, en thread
        extra["in_library"] = bool(on)  # optimiste ; restauré par rollback si échec (constat #19)
        media.extra = extra
        self._update_daemon_library_button()

    def _daemon_mark(self, kind: str, tmdb_id: int, season: int | None, episode: int | None,
                     watched: bool, holder: dict | None = None) -> None:
        """Marque vu/non vu côté daemon (saison, épisode) + état local immédiat."""
        if watched:
            fn = lambda: self.client.mark_watched(kind, tmdb_id, season=season, episode=episode)
        else:
            fn = lambda: self.client.mark_unwatched(kind, tmdb_id, season=season, episode=episode)
        prev = bool(holder.get("watched")) if isinstance(holder, dict) else None

        def rollback(msg, _prev=prev, _holder=holder):
            if isinstance(_holder, dict):
                _holder["watched"] = _prev
            self.notify(tr("toast.action_failed").format(message=msg), "error")
            self._render()

        self._start_detail_fetch(fn, on_failed=rollback)
        if isinstance(holder, dict):
            holder["watched"] = bool(watched)  # optimiste ; restauré par rollback si échec (constat #19)
        self._render()

    def _set_view(self, view: str) -> None:
        self._view = view
        self._render()

    def _populate_header(self, extra: dict) -> None:
        """Remplit meta + chips + casting depuis les infos disponibles (extra recherche + fiche daemon)."""
        # l'année n'est pas répétée ici : elle est déjà en chip (évite le doublon)
        kind = str(extra.get("media_type") or extra.get("type") or "")
        kind_key = f"kind.{kind}"
        meta_parts = [tr(kind_key) if tr(kind_key) != kind_key else kind]
        rating = extra.get("rating")
        if isinstance(rating, (int, float)):
            meta_parts.append(f"\u2605 {rating:.1f}")
        self.meta_label.setText(" \u00B7 ".join(p for p in meta_parts if p))
        tagline = extra.get("tagline")
        self.tagline_label.setText(str(tagline) if tagline else "")
        # chips
        while self.chips_row.count():
            w = self.chips_row.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        chips = []
        # la note n'est PAS en chip : elle est déjà dans la ligne meta (évite le doublon)
        if extra.get("year"):
            chips.append(str(extra.get("year")))
        for g in (extra.get("genres") or []):
            # AniList fournit des dicts {"id", "name"} (anime.py) ; TMDB des strings.
            # Sans normalisation, str(dict) donnait des chips énormes -> overflow horizontal.
            chips.append(str(g.get("name") or g) if isinstance(g, dict) else str(g))
        if extra.get("number_of_seasons"):
            chips.append(tr_plural("detail.seasons_count", int(extra.get("number_of_seasons") or 0)))
        if extra.get("episode_runtime"):
            chips.append(tr("detail.min_per_ep").format(n=extra.get("episode_runtime")))
        if extra.get("runtime"):
            chips.append(tr("detail.minutes").format(n=extra.get("runtime")))
        if extra.get("status"):
            status = str(extra.get("status"))
            status_key = f"status.{status}"
            chips.append(tr(status_key) if tr(status_key) != status_key else status)
        for text in chips:
            c = QLabel(text)
            c.setObjectName("chip")
            self.chips_row.addWidget(c)
        self.chips_row.addStretch(1)
        # casting en badges (un chip par acteur, lien person:<tmdb_id> cliquable)
        self._fill_cast(extra.get("cast") or [])
        overview = extra.get("overview")
        self.overview_label.setText(str(overview) if overview else "")
        # bande-annonce : première vidéo YouTube de type Trailer
        videos = extra.get("videos") or []
        trailer = next((v for v in videos if isinstance(v, dict)
                       and v.get("site") == "YouTube" and v.get("type") == "Trailer" and v.get("key")), None)
        self._trailer_key = str(trailer["key"]) if trailer else ""
        self.trailer_btn.setVisible(bool(self._trailer_key))

    def _fill_cast(self, cast: list) -> None:
        """Casting en badges (comme les tags) : préfixe « Avec : » + un chip par acteur.

        Chip en rich text avec lien person:<tmdb_id> quand l'id TMDB est connu
        (cliquable -> page personne) ; rangée cachée sans acteur."""
        while self.cast_row.count():
            w = self.cast_row.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        entries = [m for m in (cast or [])[:8] if isinstance(m, dict) and m.get("name")]
        if entries:
            prefix = QLabel(tr("detail.cast"))
            prefix.setObjectName("castPrefix")
            self.cast_row.addWidget(prefix)
        for m in entries:
            pid = m.get("tmdb_id")
            name = str(m["name"])
            c = QLabel()
            c.setObjectName("chip")
            c.setProperty("cast", True)  # badge acteur : texte blanc (QSS [cast="true"])
            character = m.get("character")
            if character:
                c.setToolTip(f"{name} — {character}")
            if pid:
                c.setTextFormat(Qt.TextFormat.RichText)
                c.setOpenExternalLinks(False)
                c.setText(f'<a href="person:{int(pid)}" style="color:inherit;text-decoration:none">{name}</a>')
                c.linkActivated.connect(self._on_cast_link)
            else:
                c.setText(name)
            self.cast_row.addWidget(c)
        self.cast_widget.setVisible(bool(entries))

    def _breadcrumb(self) -> str:
        names = {"media": "", "seasons": tr("detail.seasons"), "episodes": tr("detail.episodes"), "streams": tr("panel.streams")}
        parts = []
        added_ep = False
        for name, payload in self._stack:
            if name == "media" and isinstance(payload, TorrentResult):
                parts.append(payload.title)
            elif name == "episodes" and isinstance(payload, dict):
                parts.append(str(payload.get("name") or tr("detail.default_season").format(n=payload.get("season_number"))))
            elif name == "person" and isinstance(payload, dict):
                person = payload.get("person") or {}
                parts.append(str(person.get("name") or tr("person.title")))
            elif name == "streams" and self.current_episode is not None:
                # on précise l'épisode ouvert (la vue streams est toujours liée à un épisode ou un film)
                s, e = self.current_episode
                parts.append(f"S{s:02d}E{e:02d}")
                added_ep = True
            elif name in ("seasons", "streams"):
                parts.append(names.get(name, name))
        # pendant le chargement NDJSON la vue est déjà "streams" mais la stack
        # ne contient pas encore ce niveau : on ajoute l'épisode quand même
        if not added_ep and self._view == "streams" and self.current_episode is not None:
            s, e = self.current_episode
            parts.append(f"S{s:02d}E{e:02d}")
        return " \u203A ".join(p for p in parts if p)

    def _render(self) -> None:
        has_content = bool(self._stack)
        self.placeholder.setVisible(self._view == "empty")
        # le hero (backdrop/poster/titre/meta/synopsis/actions) reste visible pendant le chargement de la liste
        self.hero.setVisible(has_content)
        self.list_area.setVisible(self._view in ("seasons", "episodes") and self._list_state != "loading")
        self.person_grid.setVisible(self._view == "person" and self._list_state != "loading")
        # pendant le chargement NDJSON, la table apparait des qu'un 1er resultat partiel arrive
        self.streams_table.setVisible(self._view == "streams" and (self._list_state != "loading" or bool(self.streams)))
        self.no_streams_label.setVisible(
            self._view == "streams" and self._list_state == "ready" and not self.streams
        )
        self.loading_label.setVisible(has_content and self._list_state == "loading")
        self.list_progress.setVisible(has_content and self._list_state == "loading")
        self.error_label.setVisible(has_content and self._list_state == "error")
        self.retry_btn.setVisible(has_content and self._list_state == "error")
        self.list_area.clear()
        # self.streams n'est PAS vidé ici : les partiels NDJSON alimentent la table
        # pendant le chargement (ils ne passent pas par la stack)
        self.breadcrumb.setText(self._breadcrumb() if has_content else "")

        if not self._stack:
            return
        if self._list_state == "loading":
            return  # la zone liste affiche le loader, le header est déjà rendu

        name, payload = self._stack[-1]
        if name == "media":
            result = payload
            self.title_label.setText(result.title)
            extra = dict(result.extra) if isinstance(result.extra, dict) else {}
            extra.setdefault("media_type", result.media_type)
            self._populate_header(extra)
            self.poster_label.setPixmap(placeholder_for(result.title, self.poster_label.size(), theme=self._theme))
        elif name == "seasons":
            # le header garde les infos du média, enrichies avec la fiche daemon (genres, casting...)
            from .rows import RowWidget

            show = payload if isinstance(payload, dict) else {}
            media = self._media_result()
            if isinstance(media, TorrentResult):
                extra = dict(media.extra) if isinstance(media.extra, dict) else {}
                for k in ("genres", "cast", "episode_runtime", "number_of_seasons",
                          "number_of_episodes", "status", "rating", "year", "overview"):
                    if show.get(k) not in (None, "", []):
                        extra[k] = show.get(k)
                extra.setdefault("media_type", media.media_type)
                self._populate_header(extra)
            for season in show.get("seasons", []):
                item = QListWidgetItem()
                item.setSizeHint(QSize(0, 64))
                item.setData(Qt.ItemDataRole.UserRole, season)
                self.list_area.addItem(item)
                meta = tr("detail.episode_count").format(count=season.get("episode_count", "?"))
                if season.get("watched"):
                    meta += " · " + tr("episode.badge.watched")
                elif season.get("watched_episodes"):
                    meta += f" · {season['watched_episodes']}/{season.get('episode_count', '?')}"
                self.list_area.setItemWidget(item, RowWidget(
                    title=tr("detail.default_season").format(n=season.get("season_number")),
                    subtitle=str(season.get("name") or ""),
                    meta=meta,
                    icon=placeholder_pixmap(f"S{season.get('season_number')}", QSize(44, 44), theme=self._theme),
                ))
        elif name == "episodes":
            from .rows import RowWidget

            season = payload if isinstance(payload, dict) else {}
            season_number = int(season.get("season_number") or 0)
            lib = self.library
            media = self._media_result()
            from ..library import work_key_of
            # pas de condition sur media.uri : une fiche TMDB a uri="" mais un tmdb_id
            # valide -> badges « vu » locaux aussi applicables (constat #16)
            wkey = ""
            if lib is not None and isinstance(media, TorrentResult):
                candidate = work_key_of(media)
                if not candidate.startswith("local:") or media.uri:
                    wkey = candidate
            for ep in season.get("episodes", []):
                item = QListWidgetItem()
                item.setSizeHint(QSize(0, 64))
                item.setData(Qt.ItemDataRole.UserRole, ep)
                self.list_area.addItem(item)
                ep_number = int(ep.get("episode_number") or 0)
                meta = str(ep.get("air_date") or "")
                watched = bool(ep.get("watched")) or (wkey and lib is not None and lib.is_episode_watched(wkey, season_number, ep_number))
                if watched:
                    meta = (meta + " · " if meta else "") + tr("episode.badge.watched")
                self.list_area.setItemWidget(item, RowWidget(
                    title=tr("detail.episode_label").format(n=ep_number, name=ep.get("name") or ""),
                    subtitle=str(ep.get("overview") or ""),
                    meta=meta,
                    icon=placeholder_pixmap(f"E{ep_number:02d}", QSize(44, 44), theme=self._theme),
                ))
        elif name == "streams":
            if isinstance(payload, dict):
                # niveau poussé par _on_fetch_done : results + episode courant
                self.streams = list(payload.get("results") or [])
                self.current_episode = payload.get("episode")
            else:
                self.streams = list(payload or [])
            self._render_streams_table()
        elif name == "person":
            data = payload if isinstance(payload, dict) else {}
            person = data.get("person") or {}
            credits = data.get("credits") or {}
            name_txt = str(person.get("name") or "")
            self.title_label.setText(name_txt)
            meta_parts = []
            if person.get("known_for_department"):
                meta_parts.append(str(person["known_for_department"]))
            if person.get("birthday"):
                meta_parts.append(str(person["birthday"]))
            if person.get("place_of_birth"):
                meta_parts.append(str(person["place_of_birth"]))
            self.meta_label.setText(" \u00b7 ".join(meta_parts))
            self.tagline_label.setText("")
            while self.chips_row.count():
                w = self.chips_row.takeAt(0).widget()
                if w is not None:
                    w.deleteLater()
            self.chips_row.addStretch(1)
            self.overview_label.setText(str(person.get("biography") or ""))
            self._fill_cast([])
            self.trailer_btn.setVisible(False)
            self.hero.set_backdrop(None)
            pid = int(person.get("tmdb_id") or 0)
            profile = person.get("profile")
            # reset placeholder AVANT le request (hit cache = émission synchrone, cf. show_media)
            self.hero.set_poster(placeholder_for(name_txt or "?", self.poster_label.size(), theme=self._theme))
            if pid and profile:
                self.loader.request(f"person:{pid}", profile, name_txt)
            # filmographie : films + séries en cartes cliquables
            self.person_grid.clear()
            self._person_thumb_items.clear()
            items = [m for m in (credits.get("movies") or []) if isinstance(m, dict)]
            items += [s for s in (credits.get("shows") or []) if isinstance(s, dict)]
            for m in items:
                r = ElementumClient._media_to_result(m)
                item = CardItem()
                item.setSizeHint(self.person_grid.card_size() + QSize(4, 4))
                item.setData(Qt.ItemDataRole.UserRole, r)
                item.setToolTip(r.title)
                self._person_card_icon(item)
                self.person_grid.addItem(item)
                self._person_thumb_items[r.title] = item
                url = r.extra.get("poster") or r.extra.get("image") or r.extra.get("backdrop")
                if url:
                    self.loader.request(r.title, url, r.title)

    def _reset_stream_filters(self) -> None:
        """Remet à zéro tous les filtres de streams (appelé à chaque nouvelle fiche,
        jamais entre les vues internes d'un même média)."""
        widgets = (
            self.seeds_chip, self.filter_input, self.exclude_input,
            self.size_combo, self.providers_combo,
        )
        for widget in widgets:
            widget.blockSignals(True)
        for button in self._quality_chips.values():
            button.blockSignals(True)
        self._quality_filter = ""
        for key, button in self._quality_chips.items():
            button.setChecked(key == "")
        self.seeds_chip.setChecked(False)
        self.filter_input.clear()
        self.exclude_input.clear()
        self.size_combo.setCurrentIndex(0)
        self._provider_sources_key = None
        self._providers_model.clear()
        for button in self._quality_chips.values():
            button.blockSignals(False)
        for widget in widgets:
            widget.blockSignals(False)
        self._update_providers_combo_text()

    def _set_quality_filter(self, q: str) -> None:
        """Filtre qualité exclusif : un seul chip :checked à la fois
        (blockSignals pendant le réajustement pour ne rien réémettre)."""
        self._quality_filter = q
        for k, b in self._quality_chips.items():
            b.blockSignals(True)
            b.setChecked(k == q)
            b.blockSignals(False)
        self._render_streams_table()

    def _rebuild_provider_filter(self) -> None:
        """Repeuple la combo multi-sources (checkable) depuis les sources distinctes présentes."""
        from .rows import filter_streams  # noqa: F401  (import local pour cycle)
        model = self._providers_model
        model.blockSignals(True)
        model.clear()
        seen = []
        for s in self.streams:
            src = s.source or "-"
            if src not in seen:
                seen.append(src)
        for src in seen:
            it = QStandardItem(src)
            it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked)
            it.setData(src, Qt.ItemDataRole.UserRole)
            model.appendRow(it)
        model.blockSignals(False)
        self._update_providers_combo_text()

    def _checked_providers(self) -> list | None:
        """None = toutes cochées (pas de filtre), sinon liste des sources cochées."""
        model = self._providers_model
        if model.rowCount() == 0:
            return None
        checked = [model.item(i).data(Qt.ItemDataRole.UserRole)
                   for i in range(model.rowCount())
                   if model.item(i).checkState() == Qt.CheckState.Checked]
        total = model.rowCount()
        return None if len(checked) == total else checked

    def _update_providers_combo_text(self) -> None:
        checked = self._checked_providers()
        if checked is None:
            self.providers_combo.lineEdit().setText(tr("streams.filter.providers_all"))
        else:
            self.providers_combo.lineEdit().setText(tr("streams.filter.providers_count").format(n=len(checked)))

    def _on_provider_toggled(self) -> None:
        self._update_providers_combo_text()
        self._render_streams_table()

    def _filtered_streams(self) -> list:
        """Streams filtrés par les chips (qualité, seeders min) + barre combinable (lot B)."""
        from .rows import filter_streams
        out = filter_streams(
            self.streams,
            text=self.filter_input.text(),
            exclude=self.exclude_input.text(),
            size_bucket_label=self.size_combo.currentData() or "",
            providers=self._checked_providers(),
            quality=self._quality_filter,
            min_seeders=10 if self.seeds_chip.isChecked() else 0,
        )
        excluded = getattr(self, "_excluded_sources", set())
        if excluded:
            out = [s for s in out if s.source not in excluded]
        return out

    def _render_streams_table(self) -> None:
        """Peuple la table depuis self.streams filtrés (appelé aussi a chaque resultat partiel NDJSON)."""
        self.streams_table.setSortingEnabled(False)  # remplissage dans l'ordre de pertinence
        self.streams_table.setRowCount(0)
        # combo sources : re-peuplée uniquement si l'ensemble des sources a change
        src_key = tuple(dict.fromkeys((s.source or "-") for s in self.streams))
        if src_key != getattr(self, "_provider_sources_key", None):
            self._provider_sources_key = src_key
            self._rebuild_provider_filter()
        self.streams_filters.setVisible(self._view == "streams" and bool(self.streams))
        if self._view == "streams" and self._list_state == "loading" and not self.streams:
            self.streams_empty.setVisible(False)
            self.streams_retry_btn.setVisible(False)
            for r in range(5):
                self.streams_table.insertRow(r)
                for c in range(self.streams_table.columnCount()):
                    sk = QTableWidgetItem("···")
                    sk.setData(_SKELETON_ROLE, "skeleton")
                    from .tokens import tokens as _tk2
                    from PySide6.QtGui import QColor
                    sk.setForeground(QColor(_tk2(self._theme)["faint"]))
                    self.streams_table.setItem(r, c, sk)
            self.streams_table.setSortingEnabled(True)
            return
        if self._view == "streams" and not self.streams:
            from ..providers.policy import FAIL_THRESHOLD, load_provider_failures
            failed = sum(1 for v in load_provider_failures().values() if int(v) >= FAIL_THRESHOLD)
            if failed:
                self.streams_empty.setText(tr("streams.empty_providers").format(n=failed))
            else:
                self.streams_empty.setText(tr("streams.empty_no_result"))
            self.streams_empty.setVisible(True)
            self.streams_retry_btn.setVisible(True)
            self.streams_table.setSortingEnabled(True)
            return
        self.streams_empty.setVisible(False)
        self.streams_retry_btn.setVisible(False)
        # colonne Épisode visible uniquement pour un épisode de série
        has_episode = self.current_episode is not None
        self.streams_table.setColumnHidden(1, not has_episode)
        from ..daemon.client import episode_cell_label
        from .tokens import tokens as _tokens
        accent = _tokens(self._theme)["accent"]
        filtered = self._filtered_streams()
        plan = [("stream", None, None, st) for st in filtered]
        for entry in plan:
            rank, stream = entry[1], entry[3]
            if rank is None:
                rank = self._rank_of(stream, filtered)
            row = self.streams_table.rowCount()
            self.streams_table.insertRow(row)
            title = QTableWidgetItem(stream.title)
            title.setData(Qt.ItemDataRole.UserRole, stream)
            self.streams_table.setItem(row, 0, title)
            if has_episode:
                s_ep, e_ep = self.current_episode
                last_s, ep_count = self._season_context(s_ep)
                ep_label, ep_exact = episode_cell_label(stream.title, s_ep, e_ep, self._absolute_episode(),
                                                       last_season=last_s, season_episode_count=ep_count)
            else:
                ep_label, ep_exact = "", False
            ep_item = QTableWidgetItem(ep_label or "—")
            if ep_exact:
                f = ep_item.font()
                f.setBold(True)
                ep_item.setFont(f)
                from PySide6.QtGui import QColor
                ep_item.setForeground(QColor(accent))
            self.streams_table.setItem(row, 1, ep_item)
            q_item = QualityTableItem(stream.quality or "-")
            q_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
            self.streams_table.setItem(row, 2, q_item)
            size_item = NumericTableItem(format_size(stream.size) if stream.size else "-")
            size_item.setData(Qt.ItemDataRole.UserRole, stream.size or 0)
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.streams_table.setItem(row, 3, size_item)
            seeds_item = NumericTableItem(str(stream.seeders))
            seeds_item.setData(Qt.ItemDataRole.UserRole, stream.seeders)
            seeds_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.streams_table.setItem(row, 4, seeds_item)  # item conservé pour le tri
            from .rows import seeders_health, seeders_per_go
            from .tokens import tokens as _tk3
            from PySide6.QtGui import QColor as _QC2
            _state = seeders_health(stream.seeders or 0)
            seeds_item.setForeground(_QC2(_tk3(self._theme)[{"ok": "ok", "warn": "warn", "low": "faint"}[_state]]))
            if _state == "ok":
                _f = seeds_item.font()
                _f.setBold(True)
                seeds_item.setFont(_f)
            ratio = seeders_per_go(stream.size, stream.seeders or 0)
            if ratio is not None:
                seeds_item.setToolTip(tr("streams.seeders_health_tooltip").format(ratio=ratio))
            self.streams_table.setItem(row, 5, QTableWidgetItem(stream.source or "-"))
            rank_item = NumericTableItem(str(rank))
            rank_item.setData(Qt.ItemDataRole.UserRole, rank)
            self.streams_table.setItem(row, 6, rank_item)
            if rank == 0:
                # ligne recommandée : 1ʳᵉ ligne post-filtre, bordure accent peinte par le delegate
                for c in range(self.streams_table.columnCount()):
                    it = self.streams_table.item(row, c)
                    if it is not None:
                        it.setData(_RECOMMENDED_ROLE, "true")
        self.streams_table.setSortingEnabled(True)
        # tri initial = pertinence (colonne rang cachee), pas un tri alphabetique
        self.streams_table.sortByColumn(6, Qt.SortOrder.AscendingOrder)

    def _on_list_context_menu(self, pos) -> None:
        """Menu contextuel de la liste : saison -> marquer la saison vu/non vu (daemon) ;
        épisode -> Lire / marquer vu ou non vu (bibliothèque locale + daemon)."""
        if self._view == "seasons":
            item = self.list_area.itemAt(pos)
            if item is None:
                return
            season = item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(season, dict):
                return
            tmdb_id = self._tmdb_id()
            if not tmdb_id:
                return
            sn = int(season.get("season_number") or 0)
            menu = QMenu(self)
            if season.get("watched"):
                menu.addAction(tr("episode.ctx.mark_unwatched"),
                               lambda: self._daemon_mark("season", tmdb_id, sn, None, False, season))
            else:
                menu.addAction(tr("episode.ctx.mark_watched"),
                               lambda: self._daemon_mark("season", tmdb_id, sn, None, True, season))
            menu.exec(self.list_area.viewport().mapToGlobal(pos))
            return
        if self._view != "episodes":
            return
        item = self.list_area.itemAt(pos)
        if item is None:
            return
        ep = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(ep, dict):
            return
        _, payload = self._stack[-1]
        season_number = int(payload.get("season_number") or 0) if isinstance(payload, dict) else 0
        ep_number = int(ep.get("episode_number") or 0)
        menu = QMenu(self)
        menu.addAction(tr("ctx.play_now"), lambda: self.open_episode(season_number, ep_number))
        lib = self.library
        media = self._media_result()
        from ..library import work_key_of
        wkey = ""
        if lib is not None and isinstance(media, TorrentResult):
            candidate = work_key_of(media)
            if not candidate.startswith("local:") or media.uri:
                wkey = candidate
        if wkey:
            if lib.is_episode_watched(wkey, season_number, ep_number):
                menu.addAction(tr("episode.ctx.mark_unwatched"),
                               lambda: self._mark_episode(wkey, season_number, ep_number, False, ep=ep))
            else:
                menu.addAction(tr("episode.ctx.mark_watched"),
                               lambda: self._mark_episode(wkey, season_number, ep_number, True, ep=ep))
        menu.exec(self.list_area.viewport().mapToGlobal(pos))

    def _mark_episode(self, work_key: str, season: int, episode: int, watched: bool, ep: dict | None = None) -> None:
        if watched:
            self.library.mark_episode_watched(work_key, season, episode)
        else:
            self.library.mark_episode_unwatched(work_key, season, episode)
        if isinstance(ep, dict):
            ep["watched"] = bool(watched)
        tmdb_id = self._tmdb_id()
        if tmdb_id:
            # état « vu » aussi côté daemon (situr brut: /api/watched/episode)
            self._daemon_mark("episode", tmdb_id, season, episode, watched, ep)
            return  # _daemon_mark appelle déjà _render()
        self._render()  # réaffiche les badges « vu »

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        if self._view == "seasons":
            season = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(season, dict):
                self.open_season(int(season.get("season_number") or 0))
        elif self._view == "episodes":
            ep = item.data(Qt.ItemDataRole.UserRole)
            _, payload = self._stack[-1]
            season_number = int(payload.get("season_number") or 0) if isinstance(payload, dict) else 0
            if isinstance(ep, dict):
                self.open_episode(season_number, int(ep.get("episode_number") or 0))
    def _with_episode_context(self, stream: TorrentResult) -> TorrentResult:
        """Enrichit le stream avec le contexte de la fiche (saison/episode/titre de
        la serie) : sert au choix du fichier vidéo par le daemon ET à la recherche
        de sous-titres (nom propre "Serie S02E02" au lieu du titre brut du torrent)."""
        if isinstance(stream.extra, dict):
            if self.current_episode is not None:
                s, e = self.current_episode
                stream.extra.setdefault("season", s)
                stream.extra.setdefault("episode", e)
            title = self.current_title()
            if title:
                stream.extra.setdefault("series_title", title)
        return stream

    def enqueue_stream_at(self, row: int) -> None:
        """Emet enqueue_requested pour le stream de la ligne `row` (testable sans menu)."""
        item = self.streams_table.item(row, 0)
        stream = item.data(Qt.ItemDataRole.UserRole) if item else None
        if isinstance(stream, TorrentResult):
            self.enqueue_requested.emit(self._with_episode_context(stream))

    def _build_streams_context_menu(self, stream: TorrentResult) -> QMenu:
        """Construit le menu contextuel d'un stream (testable sans exec)."""
        from ..providers.policy import provider_home_url
        menu = QMenu(self)
        act_play = menu.addAction(tr("ctx.play_now"))
        act_queue = menu.addAction(tr("ctx.add_to_queue"))
        menu.addSeparator()
        act_magnet = menu.addAction(tr("ctx.copy_magnet"))
        act_title = menu.addAction(tr("ctx.copy_title"))
        home = provider_home_url(stream.source)
        act_page = menu.addAction(tr("ctx.open_provider_page"))
        act_page.setEnabled(home is not None)
        menu.addSeparator()
        act_exclude = menu.addAction(tr("ctx.exclude_provider"))
        act_play.setData("play")
        act_queue.setData("queue")
        act_magnet.setData("magnet")
        act_title.setData("title")
        act_page.setData("page")
        act_exclude.setData("exclude")
        return menu

    def _on_streams_retry(self) -> None:
        """Réessaie l'épisode ou le film réellement affiché, jamais le dernier
        fetch de détail (_detail_media peut être un média précédent)."""
        if self.current_episode is not None:
            season, episode = self.current_episode
            if self._stack and self._stack[-1][0] == "streams":
                self._stack.pop()  # évite de dupliquer le niveau streams dans la pile
            self.open_episode(season, episode)
            return
        media = self._media_result()
        if isinstance(media, TorrentResult):
            self.show_media(media, preserve_history=self._current_media_index() > 0)

    @staticmethod
    def _rank_of(stream, filtered) -> int:
        """Rang de pertinence d'un stream dans la liste filtrée."""
        for i, s in enumerate(filtered):
            if s is stream:
                return i
        return len(filtered) - 1

    def _on_streams_sort_changed(self, col: int, _order) -> None:
        """Mémorise la colonne de tri."""
        self._streams_sort_col = col
        self._render_streams_table()

    def _apply_streams_columns(self, columns) -> None:
        """Applique la visibilité des colonnes persistées."""
        visible = set(columns or [])
        for col, key in _STREAMS_COL_KEYS.items():
            self.streams_table.setColumnHidden(col, key not in visible)

    def _build_streams_header_menu(self) -> QMenu:
        """Menu clic droit sur l'en-tête : colonnes masquables (sauf rang)."""
        menu = QMenu(self)
        title = menu.addAction(tr("streams.columns"))
        title.setEnabled(False)
        for col, key in _STREAMS_COL_KEYS.items():
            act = menu.addAction(tr(_STREAMS_COL_LABELS[col]))
            act.setCheckable(True)
            act.setChecked(not self.streams_table.isColumnHidden(col))
            act.setData(col)
        return menu

    def _apply_header_menu(self, menu) -> None:
        """Applique les cases cochées du menu en-tête et persiste streams_columns."""
        visible = []
        for act in menu.actions():
            col = act.data()
            if not isinstance(col, int):
                continue
            self.streams_table.setColumnHidden(col, not act.isChecked())
            if act.isChecked():
                visible.append(_STREAMS_COL_KEYS[col])
        from ..config import load_settings, save_settings
        settings = load_settings()
        settings.streams_columns = visible
        save_settings(settings)

    def _on_streams_header_menu(self, pos) -> None:
        menu = self._build_streams_header_menu()
        chosen = menu.exec(self.streams_table.horizontalHeader().mapToGlobal(pos))
        if chosen is not None and isinstance(chosen.data(), int):
            self._apply_header_menu(menu)

    def _on_streams_context_menu(self, pos) -> None:
        item = self.streams_table.itemAt(pos)
        if item is None:
            return
        stream = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(stream, TorrentResult):
            return
        menu = self._build_streams_context_menu(stream)
        chosen = menu.exec(self.streams_table.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        action = chosen.data()
        if action == "play":
            self.play_requested.emit(self._with_episode_context(stream))
        elif action == "queue":
            self.enqueue_requested.emit(self._with_episode_context(stream))
        elif action == "magnet":
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.clipboard().setText(stream.uri)
        elif action == "title":
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.clipboard().setText(stream.title)
        elif action == "page":
            from ..providers.policy import provider_home_url
            from PySide6.QtGui import QDesktopServices
            from PySide6.QtCore import QUrl
            home = provider_home_url(stream.source)
            if home:
                QDesktopServices.openUrl(QUrl(home))
        elif action == "exclude":
            from ..providers.policy import exclude_provider
            if exclude_provider(stream.source):
                self._excluded_sources = getattr(self, "_excluded_sources", set()) | {stream.source}
                self._render_streams_table()

    def _on_stream_activated(self, row: int, col: int) -> None:
        """Double-clic ou Entree sur une ligne de stream -> lecture."""
        if self._view != "streams":
            return
        item = self.streams_table.item(row, 0)
        stream = item.data(Qt.ItemDataRole.UserRole) if item else None
        if isinstance(stream, TorrentResult):
            self.play_requested.emit(self._with_episode_context(stream))
