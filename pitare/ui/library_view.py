"""Vue Bibliothèque v2 : sections repliables en carrousel — En cours, Favoris,
Suivi, Vus, Torrents bruts, Historique (groupé par œuvre).

Les entrées sont des œuvres (`works`, clé work_key : media_key TMDB ou
`local:<uri>` pour un torrent brut). Cartes poster façon catalogue, vignettes
mises en cache disque. Filtre par titre + tri (récents/titre) + onglets de sections
en chips soft checkables exclusifs en haut de vue.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..config import default_config_dir
from ..daemon.client import TorrentResult
from ..i18n import tr, tr_plural
from ..library import Library, has_media_identity
from . import icons as ui_icons
from .card_grid import CardGrid, CardItem
from .empty_state import ICON_COLOR
from .section import CollapsibleSection
from .thumbnails import CARD_SIZE, ThumbnailLoader, card_meta, compose_card, placeholder_pixmap

SECTION_KEYS = ("ongoing", "library", "watched", "torrents", "history")


class _SeasonsWorker(QThread):
    """Récupère les saisons TMDB d'une œuvre en arrière-plan (épisode suivant / vu)."""

    done = Signal(str, list)  # work_key, seasons
    failed = Signal(str)  # work_key

    def __init__(self, client, tmdb_id: int, work_key: str) -> None:
        super().__init__()
        self._client = client
        self._tmdb_id = tmdb_id
        self._work_key = work_key
        self.cancelled = False

    def run(self) -> None:
        try:
            show = self._client.show(self._tmdb_id)
            seasons = show.get("seasons", []) if isinstance(show, dict) else []
        except Exception:
            if not self.cancelled:
                self.failed.emit(self._work_key)
            return
        if not self.cancelled:
            self.done.emit(self._work_key, seasons)


class LibraryView(QWidget):
    play_requested = Signal(object)  # TorrentResult (reprise de lecture)
    open_media = Signal(object)  # dict work -> fiche média de MainWindow
    next_episode_requested = Signal(object)  # dict work -> lecture de l'épisode suivant

    def __init__(self, library: Library, client=None, lib_cache=None) -> None:
        super().__init__()
        self.library = library
        self.client = client  # ElementumClient, pour les saisons TMDB (épisode suivant / vu)
        self.lib_cache = lib_cache  # DaemonLibraryCache (bouton bibliothèque / section daemon)
        self._theme = "dark"  # propagated via set_theme (F12)
        self.loader = ThumbnailLoader(default_config_dir() / "thumbs", theme=self._theme)
        self.loader.loaded.connect(self._on_thumbnail)
        self._thumb_items: dict[str, list[QListWidgetItem]] = {}  # work_key -> items (multi-sections)
        self._last_open: dict[str, float] = {}  # debounce des clics (double-clic = 2 signaux)
        self._seasons_workers: list[_SeasonsWorker] = []  # refs vivantes jusqu'au finished
        self._seasons: dict[str, list[dict]] = {}  # work_key -> saisons TMDB connues
        self.destroyed.connect(self.loader.stop)
        self.destroyed.connect(self._stop_workers)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        # barre d'outils : filtre + tri + résumé + tout supprimer
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("librarySearch")
        self.search_edit.setPlaceholderText(tr("library.search.placeholder"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMaximumWidth(320)  # les onglets + 'Tout supprimer' gardent la place à droite
        self.search_edit.textChanged.connect(lambda _t: self.refresh())
        bar.addWidget(self.search_edit)
        self.sort_box = QComboBox()
        self.sort_box.addItem(tr("library.sort.recent"), "recent")
        self.sort_box.addItem(tr("library.sort.title"), "title")
        self.sort_box.currentIndexChanged.connect(lambda _i: self.refresh())
        bar.addWidget(self.sort_box)
        # onglets de sections en chips soft checkables exclusifs (N6) : « En cours (1) »…
        self.tabs_bar = QWidget()
        self.tabs_bar.setObjectName("libraryTabs")
        self.tabs_layout = QHBoxLayout(self.tabs_bar)
        self.tabs_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs_layout.setSpacing(8)
        self._tab_buttons: dict[str, QPushButton] = {}  # clé de section -> chip
        self._tab_keys: list[str] = []  # sections ayant des entrées (ordre des onglets)
        self._active_section: str | None = None  # section filtrée (None = toutes affichées)
        bar.addWidget(self.tabs_bar, 1)  # les onglets prennent la place restante, bouton visible
        self.clear_btn = QPushButton(tr("library.clear_all"))
        self.clear_btn.setObjectName("danger")
        self.clear_btn.setVisible(False)
        self.clear_btn.clicked.connect(self._clear_all)
        bar.addWidget(self.clear_btn)
        layout.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll, 1)

        self.container = QWidget()
        self.body = QVBoxLayout(self.container)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(24)
        self.scroll.setWidget(self.container)

        self.sections: dict[str, QListWidget] = {}
        self._section_blocks: dict[str, CollapsibleSection] = {}
        self._collapsed: dict[str, bool] = {}
        self._grid_mode: dict[str, bool] = {}
        for key in SECTION_KEYS:
            sec = CollapsibleSection(tr(f"library.section.{key}"), allow_grid=True)
            sec.collapsed_changed.connect(lambda c, k=key: self._on_section_toggled(k, not c))
            sec.header.grid_toggled.connect(lambda g, k=key: self._on_grid_toggled(k, g))
            self.body.addWidget(sec)
            grid = self._make_grid()
            sec.add_body(grid)
            self.sections[key] = grid
            self._section_blocks[key] = sec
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

    def _make_grid(self) -> CardGrid:
        grid = CardGrid()
        grid.setObjectName("cardGrid")
        # carrousel par défaut : une ligne horizontale scrollable (voir _apply_grid_flow)
        grid.set_grid_mode(False)
        grid.setMinimumHeight(CARD_SIZE.height() + 24)
        grid.set_card_icon_fn(self._card_icon)  # hover : overlay + meta (2026-12-13)
        grid.card_size_changed.connect(lambda size, g=grid: self._refit_grid(g, size))
        grid.clicked.connect(lambda _idx, g=grid: self._on_card_clicked(g))
        grid.itemActivated.connect(lambda _it, g=grid: self._on_card_clicked(g))  # Entrée clavier
        grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        grid.customContextMenuRequested.connect(lambda pos, g=grid: self._show_context_menu(g, pos))
        return grid

    def _on_section_toggled(self, key: str, expanded: bool) -> None:
        self._collapsed[key] = not expanded

    def _on_grid_toggled(self, key: str, grid_mode: bool) -> None:
        self._grid_mode[key] = grid_mode
        self._apply_grid_flow(key)
        self._adjust_heights()

    def _apply_grid_flow(self, key: str) -> None:
        grid = self.sections.get(key)
        if grid is None:
            return
        grid.set_grid_mode(bool(self._grid_mode.get(key, False)))  # grille pleine largeur / carrousel (2026-12-14)
        grid.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # scroll externe (QScrollArea parent)

    # --- contenu ---------------------------------------------------------------

    @staticmethod
    def _history_entry(entry: dict, work: dict, work_key: str) -> dict:
        """Carte Historique = entrée de lecture fusionnée avec l'œuvre canonique :
        conserve kind/tmdb_id/poster/overview pour rouvrir la bonne fiche."""
        def as_int(value) -> int:
            try:
                return int(value or 0)
            except (TypeError, ValueError):
                return 0

        parts = work_key.split(":")
        tmdb_id = as_int(entry.get("tmdb_id") or work.get("tmdb_id"))
        # lecture tolérante d'une vieille clé "anilist:<id>" (legacy) : sert encore
        # à déduire le kind, mais aucun anilist_id n'est plus propagé
        legacy_anilist = len(parts) == 2 and parts[0] == "anilist"
        if len(parts) == 3 and parts[0] == "tmdb":
            tmdb_id = tmdb_id or as_int(parts[2])
        kind = entry.get("kind") or work.get("kind")
        if not kind or kind == "history":
            if legacy_anilist and not tmdb_id:
                kind = "tv"  # un anime est une série côté TMDB
            elif len(parts) == 3 and parts[0] == "tmdb":
                kind = parts[1]
            else:
                kind = "movie"
        return {
            **work,
            "work_key": work_key,
            "title": entry.get("title") or work.get("title") or work.get("last_title") or "",
            "uri": entry.get("uri", ""),
            "progress": entry.get("progress", 0),
            "last_played": entry.get("last_played") or entry.get("updated") or 0,
            "kind": kind,
            "poster": entry.get("poster") or work.get("poster") or "",
            "overview": entry.get("overview") or work.get("overview") or "",
            "tmdb_id": tmdb_id,
            "last_season": entry.get("season", work.get("last_season")),
            "last_episode": entry.get("episode", work.get("last_episode")),
        }

    def _daemon_library_entries(self) -> list[dict]:
        """Section « Ma bibliothèque » : œuvres du daemon Elementum (source de vérité).

        Daemon joignable -> liste paginée complète (métadonnées riches). Daemon éteint
        -> repli sur le cache local read-only (ids seuls, cartes minimales)."""
        if self.client is None:
            return self._cache_only_entries()
        try:
            out: list[dict] = []
            for kind in ("movies", "shows"):
                page = 1
                while True:
                    batch = self.client.library_list(kind, page=page)
                    if not batch:
                        break
                    for r in batch:
                        extra = r.extra if isinstance(r.extra, dict) else {}
                        tmdb_id = int(extra.get("tmdb_id") or 0)
                        if not tmdb_id:
                            continue
                        out.append({
                            "work_key": f"tmdb:{'tv' if kind == 'shows' else 'movie'}:{tmdb_id}",
                            "kind": "tv" if kind == "shows" else "movie",
                            "tmdb_id": tmdb_id,
                            "title": extra.get("show_title") or r.title,
                            "poster": extra.get("poster") or extra.get("image") or "",
                            "overview": extra.get("overview") or "",
                        })
                    page += 1
                if self.lib_cache is not None:
                    # cache local read-only synchronisé avec la réponse daemon
                    self.lib_cache.data[kind] = sorted({int(w["tmdb_id"]) for w in out
                                                        if w["kind"] == ("tv" if kind == "shows" else "movie")})
            if self.lib_cache is not None:
                self.lib_cache.data["fetched_at"] = int(time.time())
                self.lib_cache.save()
            return out
        except Exception:
            return self._cache_only_entries()  # daemon éteint : lecture seule du cache

    def _cache_only_entries(self) -> list[dict]:
        """Repli hors ligne : entrées minimales bâties depuis le cache local (ids TMDB)."""
        out: list[dict] = []
        cache = self.lib_cache
        if cache is None:
            return out
        for kind, prefix, k in (("movies", "movie", "movie"), ("shows", "tv", "tv")):
            for tmdb_id in cache.data.get(kind, []):
                out.append({"work_key": f"tmdb:{prefix}:{tmdb_id}", "kind": k,
                            "tmdb_id": tmdb_id, "title": "", "poster": "", "overview": ""})
        return out

    def _entries(self) -> dict[str, list[dict]]:
        works = self.library.works()
        ongoing = [w for w in works if w.get("last_uri") and 0.02 <= float(w.get("last_progress") or 0) < 0.98]
        library = self._daemon_library_entries()
        watched = [w for w in works if self.library.work_watched(w.get("work_key") or "", self._seasons.get(w.get("work_key") or ""))]
        torrents = [w for w in works if (w.get("work_key") or "").startswith("local:")]
        # historique groupé par œuvre (une carte par work_key, dernière lecture)
        by_work: dict[str, dict] = {}
        for e in self.library.history():
            wk = e.get("work_key") or f"local:{e.get('uri', '')}"
            cur = by_work.get(wk)
            if cur is None or (e.get("last_played") or 0) > (cur.get("last_played") or 0):
                work = self.library.data["works"].get(wk, {})
                by_work[wk] = self._history_entry(e, work, wk)
        history = sorted(by_work.values(), key=lambda e: e.get("last_played") or 0, reverse=True)
        return {"ongoing": ongoing, "library": library, "watched": watched,
                "torrents": torrents, "history": history}

    def refresh(self) -> None:
        # grid.clear() supprime les items Qt : on vide leurs refs ici, sinon les
        # callbacks de vignettes/rethème rappelaient _card_icon sur des objets C++
        # supprimés (RuntimeError) et la mémoire gonflait à chaque refresh (constat #6)
        self._thumb_items.clear()
        entries = self._entries()
        if self._active_section is not None and not entries.get(self._active_section):
            self._active_section = None  # section active vidée (suppression...) -> tout réafficher
        q = self.search_edit.text().strip().lower()
        sort_mode = self.sort_box.currentData() or "recent"
        total = 0
        for key, grid in self.sections.items():
            items = entries[key]
            if q:
                items = [w for w in items if q in (w.get("last_title") or w.get("title") or "").lower()]
            if sort_mode == "title":
                items = sorted(items, key=lambda w: (w.get("last_title") or w.get("title") or "").lower())
            else:
                items = sorted(items, key=lambda w: w.get("last_played") or w.get("last_updated") or w.get("updated") or 0, reverse=True)
            total += len(entries[key])
            grid.clear()
            for w in items:
                self._add_card(grid, w)
            block = self._section_blocks[key]
            visible = bool(items)
            # affichée si la biblio la contient (même filtrée à 0) et pas écartée par l'onglet actif
            block.setVisible(bool(entries[key]) and (self._active_section is None or key == self._active_section))
            if visible:
                block.set_collapsed(self._collapsed.get(key, False))
                block.set_grid_mode(self._grid_mode.get(key, False))
                self._apply_grid_flow(key)
        has = total > 0
        self.empty_wrap.setVisible(not has)
        self.scroll.setVisible(has)
        self.clear_btn.setVisible(has)
        self._update_tabs(entries)
        self._adjust_heights()

    # --- onglets de sections (chips soft exclusifs) ---------------------------

    def _update_tabs(self, entries: dict[str, list[dict]]) -> None:
        """Onglets de la barre d'outils : un chip « Section (n) » par section non vide.

        Les chips ne sont (re)créés que si l'ensemble des sections change ; à chaque
        refresh, seuls les libellés (compteurs) et l'état coché sont mis à jour en
        place. L'état coché est exclusif (un seul onglet actif, posé avec
        blockSignals) et reflète self._active_section.
        """
        desired = [k for k in SECTION_KEYS if entries.get(k)]
        if desired != self._tab_keys:
            while self.tabs_layout.count():
                item = self.tabs_layout.takeAt(0)
                w = item.widget() if item is not None else None
                if w is not None:
                    w.setParent(None)
                    w.deleteLater()
            self._tab_buttons = {}
            self._tab_keys = desired
            for key in desired:
                btn = QPushButton(self.tabs_bar)
                btn.setObjectName("chipSoft")
                btn.setCheckable(True)
                btn.setProperty("sectionKey", key)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setToolTip(tr("library.tab.show_only"))
                btn.clicked.connect(lambda _checked=False, k=key: self._on_tab_clicked(k))
                self.tabs_layout.addWidget(btn)
                self._tab_buttons[key] = btn
            self.tabs_layout.addStretch(1)
        for key in desired:
            btn = self._tab_buttons[key]
            btn.setText(f"{tr('library.section.' + key)} ({len(entries[key])})")
            btn.blockSignals(True)  # exclusivité manuelle : état posé sans réémettre
            btn.setChecked(key == self._active_section)
            btn.blockSignals(False)
        self.tabs_bar.setVisible(bool(desired))

    def _on_tab_clicked(self, key: str) -> None:
        """Clic sur un onglet : n'affiche que cette section (re-clic sur l'actif = toutes)."""
        self._active_section = None if self._active_section == key else key
        self.refresh()

    def _card_icon(self, item, hover: bool = False) -> None:
        """Icône d'une card bibliothèque (repos ou hover) : vignette + badge % +
        barre de progression + overlay/meta au hover. Sert au rendu, aux vignettes,
        au rethème et au survol (set_card_icon_fn)."""
        w = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(w, dict):
            return
        title = w.get("last_title") or w.get("title") or w.get("work_key", "?")
        key = w.get("work_key") or title
        pix = self.loader.get(key) or placeholder_pixmap(title, theme=self._theme)
        item.setIcon(compose_card(pix, title, w.get("_badge") or "",
                                  progress=float(w.get("_progress") or -1.0),
                                  theme=self._theme, hover=hover, meta=card_meta(w)))

    def _refit_grid(self, grid, size) -> None:
        """Cards dynamiques (2026-12-13) : nouvelle taille -> sizeHint + recomposition de chaque carte."""
        hint = size + QSize(4, 4)
        for i in range(grid.count()):
            item = grid.item(i)
            item.setSizeHint(hint)
            self._card_icon(item)

    def _add_card(self, grid: QListWidget, w: dict) -> None:
        item = CardItem()
        item.setSizeHint(grid.card_size() + QSize(4, 4))
        item.setData(Qt.ItemDataRole.UserRole, w)
        title = w.get("last_title") or w.get("title") or w.get("work_key", "?")
        item.setToolTip(title)
        grid.addItem(item)
        key = w.get("work_key") or title
        self._thumb_items.setdefault(key, []).append(item)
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
        self._card_icon(item)
        url = w.get("poster") or w.get("image")
        if url:
            self.loader.request(key, url, title)

    def _adjust_heights(self) -> None:
        for key, grid in self.sections.items():
            n = grid.count()
            if not n or self._collapsed.get(key):
                continue
            card = grid.card_size()  # taille dynamique en mode grille (2026-12-13), CARD_SIZE en carrousel
            if self._grid_mode.get(key):
                cols = max(1, (self.scroll.viewport().width() - 8) // (card.width() + 16))
                rows = -(-n // cols)
                grid.setFixedHeight(rows * (card.height() + 4 + 16))
            else:
                grid.setFixedHeight(card.height() + 4 + 8)  # carrousel : une ligne

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._adjust_heights()

    # --- actions cartes --------------------------------------------------------

    def _claim_open(self, key: str, delay: float = 0.5) -> bool:
        now = time.monotonic()
        if now - self._last_open.get(key, 0.0) < delay:
            return False
        self._last_open[key] = now
        return True

    def _current_work(self, grid: QListWidget) -> dict | None:
        item = grid.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _work_torrent(self, w: dict) -> TorrentResult:
        return TorrentResult(
            title=w.get("last_title") or w.get("title") or "",
            uri=w.get("last_uri") or w.get("uri") or "",
            media_type=w.get("kind") if w.get("kind") != "history" else "movie",
            extra={"work_key": w.get("work_key", ""), "local": True,
                   "season": w.get("last_season"), "episode": w.get("last_episode"),
                   "tmdb_id": w.get("tmdb_id") or 0},
        )

    def _on_card_clicked(self, grid: QListWidget) -> None:
        """Clic carte : une œuvre identifiée ouvre sa fiche ; seul un torrent brut
        local (pas d'identité TMDB) reprend directement la lecture."""
        key = id(grid)
        if not self._claim_open(f"grid{key}"):
            return
        w = self._current_work(grid)
        if not w:
            return
        if has_media_identity(w):
            self.open_media.emit(w)
        elif w.get("last_uri") or w.get("uri"):
            self.play_requested.emit(self._work_torrent(w))
        else:
            self.open_media.emit(w)

    # --- menu contextuel --------------------------------------------------------

    def _context_actions_for(self, grid: QListWidget) -> list:
        """Actions contextuelles de la carte courante (testable sans exec de menu)."""
        w = self._current_work(grid)
        if not w:
            return []
        key = w.get("work_key") or ""
        actions = []
        if w.get("last_uri") or w.get("uri"):
            actions.append(("resume", tr("library.ctx.resume"), lambda: self.play_requested.emit(self._work_torrent(w))))
        tmdb_id = int(w.get("tmdb_id") or 0)
        if tmdb_id and w.get("kind") in ("tv", "episode", None):
            actions.append(("next_episode", tr("library.ctx.next_episode"), lambda: self._request_next_episode(w)))
        actions.append(("open", tr("library.ctx.open"), lambda: self.open_media.emit(w)))
        tmdb_id = int(w.get("tmdb_id") or 0)
        if tmdb_id and self.client is not None:
            actions.append(("remove_from_library", tr("library.ctx.remove_from_library"),
                            lambda: self._remove_from_daemon_library(w)))
        watched = self.library.work_watched(key, self._seasons.get(key))
        if watched:
            actions.append(("mark_unwatched", tr("library.ctx.mark_unwatched"), lambda: self._toggle_watched(w, False)))
        else:
            actions.append(("mark_watched", tr("library.ctx.mark_watched"), lambda: self._toggle_watched(w, True)))
        actions.append(("delete", tr("library.ctx.delete"), lambda: self._delete_card(grid)))
        return actions

    def _show_context_menu(self, grid: QListWidget, pos) -> None:
        entries = self._context_actions_for(grid)
        if not entries:
            return
        menu = QMenu(self)
        for _name, label, fn in entries:
            menu.addAction(label, fn)
        menu.exec(grid.viewport().mapToGlobal(pos))

    def _remove_from_daemon_library(self, w: dict) -> None:
        """Retire l'œuvre de la bibliothèque daemon (DELETE) + cache local, puis refresh."""
        tmdb_id = int(w.get("tmdb_id") or 0)
        if not tmdb_id or self.client is None:
            return
        kind = "shows" if (w.get("kind") or "") in ("tv", "show", "anime", "episode") else "movies"
        try:
            self.client.library_remove(kind, tmdb_id)
            if self.lib_cache is not None:
                self.lib_cache.set(kind, tmdb_id, False)
        except Exception as exc:
            QMessageBox.warning(self, tr("confirm.title"), tr("toast.action_failed").format(message=str(exc)))
            return
        self.refresh()

    def _request_next_episode(self, w: dict) -> None:
        """Épisode suivant autonome : calcule les saisons en worker si besoin, puis émet."""
        key = w.get("work_key") or ""
        tmdb_id = int(w.get("tmdb_id") or 0)
        if tmdb_id and self.client is not None and key not in self._seasons:
            self._fetch_seasons(tmdb_id, key, then=lambda: self._emit_next_episode(w))
        else:
            self._emit_next_episode(w)

    def _fetch_seasons(self, tmdb_id: int, work_key: str, then=None) -> None:
        worker = _SeasonsWorker(self.client, tmdb_id, work_key)
        worker.done.connect(lambda k, s: self._on_seasons_done(k, s, then))
        worker.failed.connect(lambda k: self._on_seasons_failed(k, then))
        self._seasons_workers.append(worker)
        worker.finished.connect(lambda w=worker: self._drop_worker(w))
        worker.start()

    def _on_seasons_done(self, work_key: str, seasons: list, then=None) -> None:
        self._seasons[work_key] = seasons
        if then:
            then()
        self.refresh()

    def _on_seasons_failed(self, work_key: str, then=None) -> None:
        if then:
            then()

    def _emit_next_episode(self, w: dict) -> None:
        key = w.get("work_key") or ""
        seasons = self._seasons.get(key)
        if seasons is not None and self.library.next_unwatched_episode(key, seasons) is None:
            return  # tout est vu : main_window notifie via le flux normal si lancé malgré tout
        w = dict(w)
        if seasons is not None:
            w["seasons"] = seasons
        self.next_episode_requested.emit(w)

    def _toggle_watched(self, w: dict, on: bool) -> None:
        """Marque l'œuvre comme vue (tous les épisodes si saisons connues, sinon progress=1)."""
        key = w.get("work_key") or ""
        seasons = self._seasons.get(key)
        if on:
            if seasons:
                for s in seasons:
                    sn = int(s.get("season_number") or 0)
                    if sn <= 0:
                        continue
                    for ep in range(1, int(s.get("episode_count") or 0) + 1):
                        self.library.mark_episode_watched(key, sn, ep)
            else:
                with self.library._lock:
                    wk = self.library.work(key)
                    wk["last_progress"] = 1.0
                    self.library._save_locked()
        else:
            if seasons:
                with self.library._lock:
                    wk = self.library.work(key)
                    wk["watched_episodes"] = []
                    self.library._save_locked()
            else:
                with self.library._lock:
                    wk = self.library.work(key)
                    wk["last_progress"] = 0.0
                    self.library._save_locked()
        self.refresh()

    def _delete_card(self, grid: QListWidget) -> None:
        w = self._current_work(grid)
        if not w:
            return
        key = w.get("work_key") or ""
        if w.get("kind") == "history" and w.get("uri"):
            msg = tr("confirm.delete_history")
            if QMessageBox.question(self, tr("confirm.title"), msg,
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            self.library.remove_history_entry(w["uri"])
        else:
            msg = tr("confirm.delete_work").format(title=w.get("title") or key)
            if QMessageBox.question(self, tr("confirm.title"), msg,
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            self.library.remove_work(key)
        self._thumb_items.pop(key, None)
        self.refresh()

    def _clear_all(self) -> None:
        n = len(self.library.data.get("works", {}))
        msg = tr_plural("confirm.clear_library", n)
        if QMessageBox.question(self, tr("confirm.title"), msg,
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.library.data["works"] = {}
        self.library.data["history"] = {}
        self.library.save()
        self._thumb_items.clear()
        self.refresh()

    def _stop_workers(self) -> None:
        for w in list(self._seasons_workers):
            w.cancelled = True
            w.wait(2000)
        self._seasons_workers.clear()

    def _drop_worker(self, worker) -> None:
        if worker in self._seasons_workers:
            self._seasons_workers.remove(worker)

    def set_theme(self, theme: str) -> None:
        """Propagates the theme to thumbnails/cards (F12: contrast in light theme)."""
        self._theme = theme
        self.loader.set_theme(theme)
        self._retheme_cards()  # u12 : recompose les cartes existantes avec le nouveau thème

    def _retheme_cards(self) -> None:
        """u12 : recompose l'icône de chaque carte affichée avec self._theme, depuis le
        pixmap en cache mémoire du loader ou le placeholder."""
        for items in list(self._thumb_items.values()):
            for item in items:
                self._card_icon(item)

    def _on_thumbnail(self, key: str, pix) -> None:
        if pix is None:
            return
        for item in self._thumb_items.get(key, []):
            self._card_icon(item)
