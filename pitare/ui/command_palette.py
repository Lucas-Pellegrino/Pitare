"""Command palette (Ctrl+K) : recherche live + actions rapides, style Raycast/Linear.

Overlay modal centré : champ en haut, résultats live en dessous (debounce 300 ms).
La recherche réutilise les workers de SearchTab (tmdb / torrents bruts) +
les entrées locales de la bibliothèque.

Fond : sur win32 la fenêtre est translucide (WA_TranslucentBackground pour laisser
passer le Mica) et le QSS ne peint PAS le fond d'une top-level translucide (mesuré
sur plateforme réelle : 100 % des pixels alpha=0 sans paintEvent) -> paintEvent
explicite, même pattern que MainWindow.paintEvent.

Clavier (depuis le champ, focus jamais transféré à la liste) : ↑/↓ avec wrap-around,
Home/End, PgUp/PgDn, Entrée = activer la sélection, Échap = fermer. Le 1er résultat
est auto-sélectionné à l'arrivée ; le survol souris synchronise la sélection.

Lignes enrichies : vignette poster 32 px arrondie (ThumbnailLoader partagé,
clé poster:{tmdb_id}) ou icône de type, titre + sous-ligne (type · année pour
les médias, qualité · seeds · taille pour les torrents).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..daemon.client import TorrentResult, rank_torrents
from ..i18n import tr
from ..library import has_media_identity
from ..media import format_size
from . import icons as ui_icons
from .empty_state import ICON_COLOR
from .search_tab import _SearchWorker
from .theme import apply_dialog_shadow
from .thumbnails import rounded_pixmap
from .tokens import tokens

# kinds d'items : "media" (fiche), "torrent" (lecture directe), "all" (voir tous les résultats), "action"
GOTO_ACTIONS = ("search", "films", "series", "anime", "downloads", "library", "settings")
GOTO_ROWS = {"search": 0, "films": 1, "series": 2, "anime": 3, "downloads": 4, "library": 5, "settings": 6}
GOTO_ICONS = {"search": "search", "films": "film", "series": "tv", "anime": "sparkles",
              "downloads": "download", "library": "bookmark", "settings": "settings"}
KIND_ICONS = {"media": "film", "torrent": "download", "action": "sparkles", "all": "search"}
THUMB_ROLE = Qt.ItemDataRole.UserRole + 1  # clé vignette poster, le UserRole garde (kind, payload)


class PaletteRow(QWidget):
    """Ligne de résultat : icône/vignette 32 px + titre (rowTitle) + sous-ligne (rowMeta)."""

    def __init__(self, title: str, sub: str, icon: QPixmap) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 5, 10, 5)
        lay.setSpacing(10)
        self.thumb = QLabel()
        self.thumb.setFixedSize(32, 32)
        self.thumb.setPixmap(icon.scaled(32, 32, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))
        lay.addWidget(self.thumb)
        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(1)
        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("rowTitle")
        texts.addWidget(self.title_lbl)
        self.sub_lbl = QLabel(sub)
        self.sub_lbl.setObjectName("rowMeta")
        texts.addWidget(self.sub_lbl)
        lay.addLayout(texts, 1)


class CommandPalette(QDialog):
    def __init__(self, main) -> None:
        super().__init__(main)
        self.main = main
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        # win32 : fond translucide -> le Mica de la fenêtre principale transparaît (effet acrylic)
        import sys

        if sys.platform.startswith("win"):
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setObjectName("commandPalette")
        apply_dialog_shadow(self)
        self.resize(640, 460)

        v = QVBoxLayout(self)
        v.setContentsMargins(16, 16, 16, 12)
        v.setSpacing(10)

        row = QHBoxLayout()
        row.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(ui_icons.pixmap("search", 16, ICON_COLOR))
        row.addWidget(ic)
        self.edit = QLineEdit()
        self.edit.setObjectName("paletteInput")
        self.edit.setPlaceholderText(tr("palette.placeholder"))
        self.edit.setClearButtonEnabled(True)
        row.addWidget(self.edit, 1)
        hint = QLabel("Ctrl+K")
        hint.setObjectName("subtitle")
        row.addWidget(hint)
        v.addLayout(row)

        self.list = QListWidget()
        self.list.setObjectName("paletteList")
        v.addWidget(self.list, 1)
        # clavier : le focus reste dans le champ, la liste ne le prend jamais
        self.edit.installEventFilter(self)
        # survol souris -> sélection synchrone
        self.list.setMouseTracking(True)
        self.list.itemEntered.connect(self._on_item_entered)

        self.footer = QLabel(tr("palette.footer.hints"))
        self.footer.setObjectName("paletteFooter")
        v.addWidget(self.footer)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(300)
        self._debounce.timeout.connect(self._run_search)
        self.edit.textChanged.connect(lambda _t: self._debounce.start())
        self.edit.returnPressed.connect(self._on_return)
        self.list.itemActivated.connect(self._on_activated)
        self.list.itemClicked.connect(self._on_activated)

        self._workers: dict[str, _SearchWorker] = {}
        self._pending: set[str] = set()  # workers de recherche pas encore terminés
        self._graveyard: list = []
        self._items: list[tuple[str, object]] = []
        self._search_gen = 0  # bump à chaque recherche : ignore les résultats des générations précédentes
        self._seen_uris: set[str] = set()  # dédup partiels/final par uri

        # vignettes des résultats média (loader partagé avec l'onglet recherche)
        self.main.search_tab.loader.loaded.connect(self._on_thumb)

        self._populate_actions()
        self.edit.setFocus()

    # --- fond translucide (win32) -------------------------------------------------

    def paintEvent(self, event) -> None:
        super().paintEvent(event)  # d'abord : le style peut repeindre le fond (QSS transparent)
        # WA_TranslucentBackground : le QSS ne peint pas le fond d'une top-level
        # translucide (mesuré plateforme réelle : 100 % alpha=0 sans ce paintEvent,
        # 0 % avec) -> on peint fond + bordure + coins arrondis nous-mêmes, APRÈS le super.
        if self.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground):
            p = QPainter(self)
            self._paint_background(p)
            p.end()

    def _paint_background(self, p: QPainter) -> None:
        """Fond + bordure + coins arrondis de la palette (testé directement en CI)."""
        s = self.main.settings
        t = tokens(s.theme, getattr(s, "accent_color", None), mica=bool(getattr(self.main, "_mica", False)))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
        p.fillPath(path, QColor(t["surface"]))
        pen = QPen(QColor(t["border_strong"]))
        pen.setWidth(1)
        p.setPen(pen)
        p.drawPath(path)

    # --- clavier --------------------------------------------------------------------

    def eventFilter(self, obj, event):
        if obj is self.edit and event.type() == QEvent.Type.KeyPress:
            k = event.key()
            if k == Qt.Key.Key_Down:
                self._move_selection(+1)
                return True
            if k == Qt.Key.Key_Up:
                self._move_selection(-1)
                return True
            if k == Qt.Key.Key_PageDown:
                self._move_selection(+10)
                return True
            if k == Qt.Key.Key_PageUp:
                self._move_selection(-10)
                return True
            if k == Qt.Key.Key_Home:
                self._select_row(self._first_selectable())
                return True
            if k == Qt.Key.Key_End:
                self._select_row(self._last_selectable())
                return True
        return super().eventFilter(obj, event)

    def _selectable(self, row: int) -> bool:
        it = self.list.item(row)
        return it is not None and bool(it.flags() & Qt.ItemFlag.ItemIsSelectable)

    def _first_selectable(self) -> int:
        for i in range(self.list.count()):
            if self._selectable(i):
                return i
        return -1

    def _last_selectable(self) -> int:
        for i in range(self.list.count() - 1, -1, -1):
            if self._selectable(i):
                return i
        return -1

    def _select_row(self, row: int) -> None:
        if row >= 0:
            self.list.setCurrentRow(row)
            self.list.scrollToItem(self.list.item(row), QAbstractItemView.ScrollHint.PositionAtCenter)

    def _move_selection(self, step: int) -> None:
        n = self.list.count()
        if n == 0:
            return
        cur = self.list.currentRow()
        if cur == -1 or not self._selectable(cur):
            nxt = self._first_selectable() if step > 0 else self._last_selectable()
        else:
            nxt = cur + step
            while 0 <= nxt < n and not self._selectable(nxt):
                nxt += step  # saute les headers
            if nxt < 0:
                nxt = self._last_selectable()   # wrap
            elif nxt >= n:
                nxt = self._first_selectable()  # wrap
        self._select_row(nxt)

    def _on_item_entered(self, item) -> None:
        row = self.list.row(item)
        if self._selectable(row):
            self.list.setCurrentRow(row)

    def _ensure_selection(self) -> None:
        """Auto-sélectionne le 1er item sélectionnable (rien n'est sélectionné)."""
        if self.list.currentRow() == -1:
            self._select_row(self._first_selectable())

    # --- contenu ---------------------------------------------------------------

    def _clear_results(self) -> None:
        self.list.clear()
        self._items = []

    def _add_header(self, text: str) -> None:
        header = QListWidgetItem()
        header.setFlags(Qt.ItemFlag.NoItemFlags)
        header.setSizeHint(QSize(0, 28))
        lbl = QLabel(text)
        lbl.setObjectName("paletteHeader")
        self.list.addItem(header)
        self.list.setItemWidget(header, lbl)

    def _add_item(self, kind: str, payload, label: str, sub: str = "", *,
                  thumb_key: str | None = None, thumb_url: str | None = None,
                  icon_name: str | None = None) -> None:
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, (kind, payload))
        item.setSizeHint(QSize(0, 48))
        self.list.addItem(item)
        self._items.append((kind, payload))
        pix = ui_icons.pixmap(icon_name or KIND_ICONS.get(kind, "sparkles"), 18, tokens(self.main.settings.theme)["muted"])
        row_w = PaletteRow(label, sub, pix)
        self.list.setItemWidget(item, row_w)
        if thumb_key:
            item.setData(THUMB_ROLE, thumb_key)
            loader = self.main.search_tab.loader
            cached = loader.get(thumb_key)
            if cached is not None:
                row_w.thumb.setPixmap(rounded_pixmap(cached, 32, 32, 8))
            else:
                loader.request(thumb_key, thumb_url, label)
        self._ensure_selection()

    def _on_thumb(self, key, pix) -> None:
        """Pose la vignette reçue sur la ligne qui porte cette clé (None = ignoré)."""
        if pix is None:
            return
        try:
            for i in range(self.list.count()):
                item = self.list.item(i)
                if item is not None and item.data(THUMB_ROLE) == key:
                    w = self.list.itemWidget(item)
                    if isinstance(w, PaletteRow):
                        w.thumb.setPixmap(rounded_pixmap(pix, 32, 32, 8))
        except RuntimeError:
            pass  # palette détruite pendant un fetch en vol

    def _media_sub(self, r) -> str:
        extra = r.extra if isinstance(r.extra, dict) else {}
        parts = []
        mt = r.media_type or extra.get("media_type") or ""
        if mt == "movie":
            parts.append(tr("kind.movie"))
        elif mt == "show":
            parts.append(tr("kind.show"))
        year = extra.get("year")
        if year:
            parts.append(str(year))
        return " · ".join(p for p in parts if p)

    def _add_media(self, r, sub_extra: str = "") -> None:
        extra = r.extra if isinstance(r.extra, dict) else {}
        sub = self._media_sub(r)
        if sub_extra:
            sub = f"{sub} · {sub_extra}" if sub else sub_extra
        thumb_key = f"poster:{extra.get('tmdb_id') or r.title}"
        url = extra.get("poster") or extra.get("image") or extra.get("backdrop")
        self._add_item("media", r, r.title, sub, thumb_key=thumb_key, thumb_url=url, icon_name="film")

    def _add_torrent(self, r) -> None:
        sub = tr("palette.torrent.sub").format(q=r.quality or "-", n=r.seeders)
        if r.size:
            sub += f" · {format_size(r.size)}"
        self._add_item("torrent", r, r.title, sub, icon_name="download")

    def _populate_actions(self) -> None:
        """Actions récentes + actions rapides affichées quand la requête est vide."""
        self._clear_results()
        recents = getattr(self.main.settings, "recent_actions", []) or []
        if recents:
            self._add_header(tr("palette.section.recent"))
            for action, arg in recents:
                label = self._action_label(action, arg)
                if label:
                    icon = "play" if action == "resume" else ("x" if action == "clear_queue" else GOTO_ICONS.get(arg, "clock") if action == "goto" else "clock")
                    self._add_item("action", (action, arg), label, icon_name=icon)
        recent_searches = getattr(self.main.settings, "recent_searches", []) or []
        if recent_searches:
            self._add_header(tr("palette.section.recent_searches"))
            for q in recent_searches:
                self._add_item("search", q, q, icon_name="clock")
        self._add_header(tr("palette.section.actions"))
        entries = self.main.library.resumable_entries()
        if entries:
            e = entries[0]
            self._add_item("action", ("resume", e), tr("palette.action.resume"), str(e.get("title", "")), icon_name="play")
        for key in GOTO_ACTIONS:
            self._add_item("action", ("goto", key), tr(f"palette.action.goto.{key}"), icon_name=GOTO_ICONS[key])
        if self.main.queue:
            self._add_item("action", ("clear_queue", None), tr("palette.action.clear_queue"), icon_name="x")

    # --- recherche live ----------------------------------------------------------

    def _run_search(self) -> None:
        query = self.edit.text().strip()
        self._search_gen += 1  # nouvelle génération : les callbacks des recherches précédentes sont ignorés
        self._seen_uris = set()
        self._raw_query = query
        # annule les workers en cours (graveyard : refs gardées jusqu'au finished)
        for w in list(self._workers.values()):
            w.cancelled = True
            w.finished.connect(lambda w=w: self._drop(w))
            self._graveyard.append(w)
        self._workers.clear()
        if not query:
            self._populate_actions()
            return
        self._clear_results()
        self._add_header(tr("palette.section.results"))
        # résultats locaux immédiats
        for r in self.main._local_results_for(query):
            if has_media_identity(r):
                self._add_media(r, tr("search.local.chip"))  # œuvre identifiée : fiche
            elif r.uri:
                self._add_torrent(r)  # torrent brut local : lecture directe
        # workers daemon (tmdb / torrents bruts) — plus de source anime AniList (2026-12-17)
        self._spawn("tmdb", _SearchWorker(lambda: self.main.client.search(query)))
        self._spawn_raw(query)
        self._pending = {"tmdb", "raw"}
        # entrée « voir tous les résultats » en dernier
        self._add_item("all", query, tr("palette.all_results"), query, icon_name="search")

    def _spawn(self, key: str, worker: _SearchWorker) -> None:
        gen = self._search_gen
        worker.done.connect(lambda res, k=key, g=gen: self._on_done(k, res, g))
        worker.failed.connect(lambda msg, k=key, g=gen: self._on_failed(k, msg, g))  # sinon _pending ne se vide jamais (constat #18)
        self._workers[key] = worker
        worker.start()

    def _spawn_raw(self, query: str) -> None:
        worker = None
        gen = self._search_gen

        def fn():
            return self.main.client.search_torrents(
                query,
                progress_cb=lambda d, t, waiting: worker.progress.emit(d, t, waiting) if worker else None,
                # partiels NDJSON branchés (avant : code mort, streams_cb jamais passé — constat #18)
                streams_cb=lambda s: worker.partial.emit(s) if worker else None,
            )

        worker = _SearchWorker(fn)
        worker.partial.connect(lambda res, g=gen: self._on_partial(res, g))
        worker.done.connect(lambda res, g=gen: self._on_done("raw", res, g))
        worker.failed.connect(lambda msg, g=gen: self._on_failed("raw", msg, g))
        self._workers["raw"] = worker
        worker.start()

    def _on_partial(self, partial: list, gen: int) -> None:
        if gen != self._search_gen:
            return  # recherche remplacée entre-temps
        for r in partial:
            if isinstance(r, TorrentResult) and r.uri not in self._seen_uris:
                self._seen_uris.add(r.uri)
                self._add_torrent(r)

    def _on_done(self, key: str, results: list, gen: int) -> None:
        if gen != self._search_gen:
            return
        self._workers.pop(key, None)
        self._pending.discard(key)
        ordered = results or []
        if key == "raw":
            # tri de pertinence à la requête (avant : ordre d'arrivée des providers)
            ordered = rank_torrents(getattr(self, "_raw_query", ""),
                                    [r for r in ordered if isinstance(r, TorrentResult)])
        for r in ordered:
            if not isinstance(r, TorrentResult):
                continue
            if r.uri:
                if r.uri in self._seen_uris:
                    continue  # déjà affiché via un partiel
                self._seen_uris.add(r.uri)
            if key == "raw":
                self._add_torrent(r)
            else:
                self._add_media(r)
        self._maybe_empty()

    def _on_failed(self, key: str, msg: str, gen: int) -> None:
        """Échec d'une source : on la retire de _pending (sinon l'état vide n'apparaît
        jamais quand tout échoue) ; les autres sources continuent (constat #18)."""
        if gen != self._search_gen:
            return
        self._workers.pop(key, None)
        self._pending.discard(key)
        self._maybe_empty()

    def _maybe_empty(self) -> None:
        """Tous les workers ont répondu sans aucun média/torrent -> état vide."""
        if not self.edit.text().strip() or self._pending:
            return
        has_results = any(k in ("media", "torrent") for k, _p in self._items)
        if not has_results:
            item = QListWidgetItem(tr("palette.empty"))
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            item.setSizeHint(QSize(0, 40))
            self.list.insertItem(max(0, self.list.count() - 1), item)  # avant l'item « all »

    def _drop(self, w) -> None:
        if w in self._graveyard:
            self._graveyard.remove(w)

    # --- activation ----------------------------------------------------------------

    def _current(self) -> tuple[str, object] | None:
        item = self.list.currentItem()
        if item is None:
            return None
        data = item.data(Qt.ItemDataRole.UserRole)
        return data if isinstance(data, tuple) else None

    def _on_return(self) -> None:
        self._on_activated(self.list.currentItem())

    def _on_activated(self, item) -> None:
        if item is None:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, tuple):
            return
        kind, payload = data
        if kind == "media":
            self.accept()
            self.main._show_detail(payload)
        elif kind == "torrent":
            self.accept()
            self.main._play(payload)
        elif kind in ("all", "search"):
            query = str(payload)
            self.accept()
            self.main.sidebar.set_current(0)
            self.main.search_tab.run_search(query, local=self.main._local_results_for(query))
        elif kind == "action":
            self._run_action(payload)
            self.accept()

    def _action_label(self, action, arg) -> str:
        if action == "goto":
            return tr(f"palette.action.goto.{arg}")
        if action == "clear_queue":
            return tr("palette.action.clear_queue")
        if action == "resume":
            title = arg.get("title", "") if isinstance(arg, dict) else ""
            return tr("palette.action.resume") + (f" — {title}" if title else "")
        return ""

    def _record_recent(self, action, arg) -> None:
        """Mémorise l'action exécutée (max 5, sans doublon) dans settings.recent_actions."""
        try:
            from ..config import default_config_dir, save_settings

            recents = [list(x) for x in (getattr(self.main.settings, "recent_actions", []) or [])]
            entry = [action, arg]
            recents = [e for e in recents if not (e[0] == action and e[1] == arg)]
            recents.insert(0, entry)
            del recents[5:]
            self.main.settings.recent_actions = recents
            save_settings(self.main.settings, default_config_dir() / "settings.json")
        except Exception:
            pass  # un setting ne doit jamais casser la palette

    def _run_action(self, payload) -> None:
        action, arg = payload
        if action == "resume":
            self.main._play_entry(arg)
        elif action == "goto":
            self.main.sidebar.set_current(GOTO_ROWS[arg])
        elif action == "clear_queue":
            self.main._clear_queue()
        self._record_recent(action, arg)

    def reject(self) -> None:
        """Échap : annule les recherches en cours avant de fermer (graveyard)."""
        for w in list(self._workers.values()):
            w.cancelled = True
            w.finished.connect(lambda w=w: self._drop(w))
            self._graveyard.append(w)
        self._workers.clear()
        self._pending.clear()
        super().reject()

    # --- géométrie ----------------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # centrée sur la fenêtre principale
        parent = self.parentWidget()
        if parent is not None:
            geo = parent.geometry()
            target_y = geo.center().y() - self.height() // 2 - 40
            self.move(geo.center().x() - self.width() // 2, target_y)
            # apparition en glissé depuis le haut (pop_in, OutCubic) — offscreen/reduce_motion : direct
            from . import motion

            self._palette_anims = getattr(self, "_palette_anims", [])
            motion.slide_down_from_top(self, target_y, from_dy=-16, keep=self._palette_anims)
