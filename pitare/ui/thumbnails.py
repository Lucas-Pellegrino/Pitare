"""Chargement asynchrone des vignettes (posters) avec cache disque et placeholder."""

from __future__ import annotations

import hashlib
import urllib.parse
from pathlib import Path

import requests
from PySide6.QtCore import QObject, QRect, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPen, QPixmap

from .tokens import ACCENT

CARD_SIZE = QSize(200, 267)

# Vignettes : uniquement HTTPS sur les hotes connus des metadonnees (TMDB, AniList).
# Une URL fournie par un provider/metadata ne doit jamais pointer ailleurs (SSRF, scheme file:...).
_THUMB_HOSTS = ("image.tmdb.org",)
_THUMB_HOST_SUFFIXES = (".anilist.co",)


def allowed_thumb_url(url: str) -> bool:
    try:
        parts = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if parts.scheme != "https" or not parts.hostname:
        return False
    host = parts.hostname.lower()
    return host in _THUMB_HOSTS or any(host == s[1:] or host.endswith(s) for s in _THUMB_HOST_SUFFIXES)


def placeholder_pixmap(title: str, size: QSize = CARD_SIZE, theme: str = "dark", initials: bool = True) -> QPixmap:
    """Dégradé 2 couleurs dérivé du titre. `initials=True` (défaut) peint les
    initiales centrées (cartes, poster) ; `initials=False` = dégradé seul,
    pour les surfaces type backdrop qui n'ont pas d'initiales (N1)."""
    digest = hashlib.sha256(title.encode("utf-8")).digest()
    c1 = QColor(digest[0], digest[1], digest[2])
    c2 = QColor(digest[3], digest[4], digest[5])
    # assourdir vers un gris bleuté : identité par titre mais sobre.
    # dark : gris bleuté moyen (55%) ; light : ardoise foncée (70%) pour garder
    # initiales blanches et titre de carte >= 4.5:1 sur le placeholder (WCAG AA, F12)
    if theme == "light":
        gray, mix_f = QColor(52, 58, 70), 0.70
    else:
        gray, mix_f = QColor(96, 106, 122), 0.55

    def _mix(c: QColor, f: float = mix_f) -> QColor:
        return QColor(
            round(c.red() * (1 - f) + gray.red() * f),
            round(c.green() * (1 - f) + gray.green() * f),
            round(c.blue() * (1 - f) + gray.blue() * f),
        )

    c1 = _mix(c1)
    c2 = _mix(c2)
    pix = QPixmap(size)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(0, 0, size.width(), size.height())
    gradient.setColorAt(0.0, c1)
    gradient.setColorAt(1.0, c2)
    painter.fillRect(pix.rect(), gradient)
    if initials:
        # initiales centrées (cartes, poster) ; un backdrop n'en a pas (N1 : initials=False)
        text = "".join(w[0] for w in title.split()[:2]).upper() or "?"
        font = QFont("DejaVu Sans", 28, QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255, 220))
        painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return pix


def placeholder_for(title: str, size: QSize = CARD_SIZE, theme: str = "dark", initials: bool = True) -> QPixmap:
    """Placeholder unifié (dégradé 2 couleurs + initiales) pour TOUTES les surfaces :
    cartes, poster de la fiche détail, hero. Alias sémantique de placeholder_pixmap.
    `initials=False` = dégradé seul (backdrop du hero, N1)."""
    return placeholder_pixmap(title, size, theme=theme, initials=initials)


class _FetchSignals(QObject):
    done = Signal(str, bytes)  # bytes bruts : AUCUN QPixmap dans le thread pool (crash natif sinon)


def scale_card(data: bytes):
    """Construit le QPixmap de carte — à appeler UNIQUEMENT dans le thread GUI."""
    pix = QPixmap()
    pix.loadFromData(data)
    if pix.isNull():
        return None
    return pix.scaled(CARD_SIZE, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)


class _FetchTask(QRunnable):
    def __init__(self, key, url, cache_path, signals):
        super().__init__()
        self.key = key
        self.url = url
        self.cache_path = cache_path
        self.signals = signals

    def run(self) -> None:
        try:
            resp = requests.get(self.url, timeout=15)
            if resp.status_code == 200 and resp.content:
                self.cache_path.write_bytes(resp.content)
                self.signals.done.emit(self.key, resp.content)  # bytes, pas de QPixmap ici
                return
        except Exception:
            pass
        self.signals.done.emit(self.key, b"")


class ThumbnailLoader(QObject):
    loaded = Signal(str, object)

    def __init__(self, cache_dir: Path, theme: str = "dark") -> None:
        super().__init__()
        self._theme = theme  # thème des placeholders émis (F12 : contraste en light)
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._pending: set[str] = set()
        self.mem: dict[str, QPixmap] = {}  # cache mémoire (hover preview backdrop, R14)
        self._signals = _FetchSignals()
        self._signals.done.connect(self._on_done)
        # pool dédié (parenté au loader) : stop() peut attendre la fin des fetchs
        # en vol, sinon le teardown détruit des tâches réseau en cours (segfault/abort)
        self._pool = QThreadPool(self)

    def stop(self) -> None:
        """Annule les fetchs en attente et attend la fin des fetchs en cours."""
        self._pool.clear()
        self._pool.waitForDone(3000)

    def set_theme(self, theme: str) -> None:
        """Thème utilisé pour les placeholders émis quand aucune vignette n'est disponible."""
        self._theme = theme

    def _on_done(self, key: str, data: bytes) -> None:
        # thread GUI : c'est ici qu'on construit le QPixmap
        self._pending.discard(key)
        pix = scale_card(data) if data else None
        if pix is not None:
            self.mem[key] = pix
        self.loaded.emit(key, pix)

    def get(self, key: str) -> QPixmap | None:
        """Pixmap en cache mémoire (None si pas encore chargé)."""
        return self.mem.get(key)

    def request(self, key: str, url: str | None, title: str, initials: bool = True) -> None:
        if key in self._pending:
            return
        cache_file = self.cache_dir / f"{hashlib.sha256(key.encode()).hexdigest()[:16]}.img"
        if cache_file.exists():
            pix = QPixmap(str(cache_file))
            if not pix.isNull():
                pix = pix.scaled(CARD_SIZE, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                self.mem[key] = pix
                self.loaded.emit(key, pix)
                return
        if not url or not allowed_thumb_url(url):
            # initials=False pour un backdrop de hero (N1 : un fond n'a pas d'initiales)
            self.loaded.emit(key, placeholder_pixmap(title, theme=self._theme, initials=initials))
            return
        self._pending.add(key)
        self._pool.start(_FetchTask(key, url, cache_file, self._signals))


def rounded_pixmap(pix: QPixmap, width: int, height: int, radius: int = 16) -> QPixmap:
    """Recadre `pix` en `width`x`height` (cover) avec coins arrondis — bannières, posters."""
    from PySide6.QtGui import QPainterPath

    out = QPixmap(width, height)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(out.rect().adjusted(0, 0, -1, -1), radius, radius)
    p.setClipPath(path)
    p.drawPixmap(out.rect(), pix.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
    p.end()
    return out


def card_flags(r) -> dict:
    """Flags de carte depuis l'extra d'un TorrentResult (état daemon : vu / progression)."""
    extra = r.extra if isinstance(getattr(r, "extra", None), dict) else {}
    try:
        progress = float(extra.get("progress") or -1.0)
    except (TypeError, ValueError):
        progress = -1.0
    if not (0.0 <= progress < 1.0):
        progress = -1.0
    return {"progress": progress, "watched": bool(extra.get("watched")), "in_library": bool(extra.get("in_library"))}


def year_of(r) -> str:
    """Annee affichable d'un resultat media (extra.year, sinon release_date/first_air_date) - '' si inconnue."""
    extra = r.extra if isinstance(getattr(r, "extra", None), dict) else {}
    y = extra.get("year")
    if y:
        return str(y)[:4]
    for k in ("release_date", "first_air_date"):
        d = extra.get(k)
        if d:
            return str(d)[:4]
    return ""


def card_meta(r) -> str:
    """Ligne meta de la card, affichee au hover : '★ note · année · 2 genres max'.

    Accepte un TorrentResult (lit `.extra`) ou directement un dict (entrées bibliothèque).
    Sources : TMDB (search item / fiche) -> `rating`, `year`, `genres` (liste de noms) ;
    AniList (via anime_to_result) -> `vote_average` (score /100 -> ramené /10), `genres`
    (liste de dicts {name}), plus `episodes_count` et `format` pour les anime :
    '★ 8.2 · 2002 · 220 ép. · TV'. Retourne '' si aucune info (torrents raw)."""
    extra = r if isinstance(r, dict) else (r.extra if isinstance(getattr(r, "extra", None), dict) else {})
    note = extra.get("rating", extra.get("vote_average"))
    try:
        note = float(note)
    except (TypeError, ValueError):
        note = None
    if note is not None and note > 10:  # AniList score /100 -> /10
        note = note / 10.0
    year = year_of(r)
    parts: list[str] = []
    if note is not None and note > 0:
        parts.append(f"★ {note:.1f}")
    if year:
        parts.append(year)
    genres = extra.get("genres")
    if isinstance(genres, list) and genres:
        names = [g if isinstance(g, str) else str(g.get("name") or "") for g in genres]
        names = [n for n in names if n]
        if names:
            parts.append(", ".join(names[:2]))
    eps = extra.get("episodes_count")
    if eps:
        try:
            parts.append(f"{int(eps)} ép.")
        except (TypeError, ValueError):
            pass
    fmt = extra.get("format")
    if fmt:
        parts.append(str(fmt))
    return " · ".join(parts)


def _draw_chip(p: QPainter, text: str, right: int, top: int) -> None:
    """Pilule sombre translucide + texte blanc centre, ancree a droite (`right`) et en haut (`top`)."""
    p.setFont(QFont("DejaVu Sans", 10, QFont.Weight.Bold))
    tw = p.fontMetrics().horizontalAdvance(text)
    chip_w, chip_h = tw + 16, 20
    cx = right - chip_w - 10
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(10, 12, 16, 165))  # pilule sombre translucide
    p.drawRoundedRect(cx, top, chip_w, chip_h, chip_h // 2, chip_h // 2)
    p.setPen(QColor(255, 255, 255))
    p.drawText(cx, top, chip_w, chip_h, Qt.AlignmentFlag.AlignCenter, text)



def elide_title_lines(title: str, font: QFont, max_width: int, max_lines: int = 2) -> list[str]:
    """Découpe `title` en au plus `max_lines` lignes, chaque ligne tenant dans
    `max_width` : wrap glouton mot par mot, puis si tout ne tient pas la dernière
    ligne est elidée avec « … » (QFontMetrics.elidedText, ElideRight).
    N4 : plus de titre coupé en plein mot sans ellipse."""
    fm = QFontMetrics(font)
    if max_lines < 1:
        return []
    text = " ".join(title.split())
    if not text:
        return []
    if fm.horizontalAdvance(text) <= max_width:
        return [text]
    # wrap glouton mot par mot
    lines: list[str] = []
    cur = ""
    for word in text.split(" "):
        cand = f"{cur} {word}" if cur else word
        if fm.horizontalAdvance(cand) <= max_width:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    # un mot isolé plus large que max_width est elidé sur sa propre ligne
    lines = [fm.elidedText(ln, Qt.TextElideMode.ElideRight, max_width) for ln in lines]
    if len(lines) <= max_lines:
        return lines
    # trop de lignes : on garde max_lines-1 lignes pleines, le reste est elidé sur la dernière
    kept = lines[: max_lines - 1]
    rest = " ".join(lines[max_lines - 1 :])
    kept.append(fm.elidedText(rest, Qt.TextElideMode.ElideRight, max_width))
    return kept


def compose_card(poster: QPixmap, title: str, quality: str, accent: str | None = None, progress: float = -1.0,
                 watched: bool = False, in_library: bool = False, year: str | None = None,
                 theme: str = "dark", radius: int = 0, hover: bool = False, meta: str = "") -> QPixmap:
    """Carte média v2 (Nocturne) : poster 2:3 PLEIN CADRE (radius=0 par défaut, arrondis
    retires), overlay dégradé, chip qualité en pilule sombre translucide, titre 12px/600
    avec ombre portée texte.
    `watched` dessine un badge coche en haut à gauche ; `in_library` un bookmark en bas à droite ;
    `progress` (0..1) une barre en bas ; `year` un badge année en haut à droite (même style que le
    chip qualité, qui passe alors juste en dessous). `theme` ne joue que sur le
    repli placeholder et l'overlay du bas : en light, overlay renforcé pour garder
    le titre blanc >= 4.5:1 même sur un poster clair (WCAG AA, F12).
    `hover=True` : l'overlay remonte (depuis 30% de hauteur, plus opaque en bas) et la
    ligne `meta` ('★ 7.8 · 2021 · Science-Fiction, Aventure', voir card_meta) s'affiche
    en 10px au-dessus du titre — pattern Jellyfin/Overseerr en grille, sans scale."""
    accent = accent or ACCENT[600]  # défaut = accent de la palette (plus de hex en dur)
    card = QPixmap(CARD_SIZE)
    card.fill(Qt.GlobalColor.transparent)
    p = QPainter(card)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    # radius=0 -> clip sur le rect PLEIN (le adjusted(0,0,-1,-1) ne sert que pour
    # l'arrondi, il rognerait les bords droit/bas même sans arrondi)
    path_rect = card.rect() if radius <= 0 else card.rect().adjusted(0, 0, -1, -1)
    from PySide6.QtGui import QPainterPath
    path = QPainterPath()
    path.addRoundedRect(path_rect, radius, radius)  # radius=0 -> rect plein cadre
    p.setClipPath(path)
    if poster.isNull():
        poster = placeholder_pixmap(title, CARD_SIZE, theme=theme)
    p.drawPixmap(card.rect(), poster.scaled(CARD_SIZE, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
    # overlay du bas : au repos, dark = fondu doux depuis 55% de hauteur (190/255 en bas) ;
    # light = renforcé dès 45% (240/255 en bas, teinte fixe 10,12,16) pour que le
    # titre blanc reste >= 4.5:1 même sur un poster/placeholder clair (WCAG AA, F12).
    # Au hover, l'overlay remonte à 30% et monte en opacité pour révéler la ligne meta.
    if hover:
        start = CARD_SIZE.height() * 0.30
        if theme == "light":
            overlay = QLinearGradient(0, start, 0, CARD_SIZE.height())
            overlay.setColorAt(0.0, QColor(10, 12, 16, 80))
            overlay.setColorAt(1.0, QColor(10, 12, 16, 245))
        else:
            overlay = QLinearGradient(0, start, 0, CARD_SIZE.height())
            overlay.setColorAt(0.0, QColor(0, 0, 0, 40))
            overlay.setColorAt(1.0, QColor(0, 0, 0, 235))
    elif theme == "light":
        overlay = QLinearGradient(0, CARD_SIZE.height() * 0.45, 0, CARD_SIZE.height())
        overlay.setColorAt(0.0, QColor(10, 12, 16, 60))
        overlay.setColorAt(1.0, QColor(10, 12, 16, 240))
    else:
        overlay = QLinearGradient(0, CARD_SIZE.height() * 0.55, 0, CARD_SIZE.height())
        overlay.setColorAt(0.0, QColor(0, 0, 0, 0))
        overlay.setColorAt(1.0, QColor(0, 0, 0, 190))
    p.fillRect(card.rect(), overlay)
    chip_top = 10
    if year:
        _draw_chip(p, str(year), card.width(), chip_top)  # badge année en haut à droite
        chip_top += 20 + 6  # le chip qualité passe juste en dessous
    if quality:
        _draw_chip(p, quality, card.width(), chip_top)
    if watched:
        # badge « vu » : disque accent en haut à gauche + coche blanche
        r = 11
        cx, cy = 10 + r, 10 + r
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(accent))
        p.drawEllipse(cx - r, cy - r, 2 * r, 2 * r)
        p.setPen(QPen(QColor(255, 255, 255), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        from PySide6.QtGui import QPainterPath as _QP
        check = _QP()
        check.moveTo(cx - 5.5, cy + 0.5)
        check.lineTo(cx - 1.5, cy + 4.5)
        check.lineTo(cx + 6.0, cy - 4.5)
        p.drawPath(check)
    # titre avec ombre portée, 2 lignes max elidées « … » via elide_title_lines (N4 : plus de coupure en plein mot)
    title_font = QFont("DejaVu Sans", 12, QFont.Weight.Bold)
    p.setFont(title_font)
    metrics = p.fontMetrics()
    max_w = CARD_SIZE.width() - 20
    line_h = metrics.height() + 2
    title_lines = elide_title_lines(title, title_font, max_w, 2)
    flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom
    text = "\n".join(title_lines)
    n_lines = max(1, len(title_lines))
    rect = QRect(10, CARD_SIZE.height() - 22 - n_lines * line_h, max_w, n_lines * line_h)  # marge sous le titre (barre de progression)
    # ligne meta au hover (★ note · année · genres), 1 ligne elidée, juste au-dessus du titre
    if hover and meta:
        meta_font = QFont("DejaVu Sans", 10)
        meta_lines = elide_title_lines(meta, meta_font, max_w, 1)
        if meta_lines:
            m_h = QFontMetrics(meta_font).height() + 2
            mrect = QRect(10, rect.top() - m_h - 2, max_w, m_h)
            mtext = meta_lines[0]
            p.setFont(meta_font)
            p.setPen(QColor(0, 0, 0, 130))
            p.drawText(mrect.adjusted(0, 1, 0, 1), int(flags), mtext)
            p.setPen(QColor(255, 255, 255, 235))
            p.drawText(mrect, int(flags), mtext)
            p.setFont(title_font)
    p.setPen(QColor(0, 0, 0, 130))
    p.drawText(rect.adjusted(0, 1, 0, 1), int(flags), text)
    p.setPen(QColor(255, 255, 255))
    p.drawText(rect, int(flags), text)
    # barre de progression (reprise) : piste sombre + remplissage accent en bas de carte
    if 0.0 <= progress < 1.0:
        bar_h = 5
        by = CARD_SIZE.height() - bar_h
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(10, 12, 16, 140))
        p.drawRect(0, by, CARD_SIZE.width(), bar_h)
        p.setBrush(QColor(accent))
        p.drawRect(0, by, int(CARD_SIZE.width() * max(0.0, min(1.0, progress))), bar_h)
    if in_library:
        # badge bibliothèque : bookmark plein en bas à droite (au-dessus de la barre de progression)
        bw, bh = 14, 18
        bx, by = card.width() - bw - 10, card.height() - bh - 8
        from PySide6.QtGui import QPainterPath as _QP2
        bm = _QP2()
        bm.moveTo(bx, by)
        bm.lineTo(bx + bw, by)
        bm.lineTo(bx + bw, by + bh)
        bm.lineTo(bx + bw / 2, by + bh - 5)
        bm.lineTo(bx, by + bh)
        bm.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(accent))
        p.drawPath(bm)
    p.end()
    return card
