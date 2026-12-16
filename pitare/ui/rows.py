"""Ligne de liste professionnelle, reutilisable dans toutes les vues :
icone/vignette + titre (gras) + sous-titre (mute) + meta a droite.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QStyledItemDelegate, QTableWidgetItem, QVBoxLayout, QWidget

_RECOMMENDED_ROLE = Qt.ItemDataRole.UserRole + 1

class RecommendedRowDelegate(QStyledItemDelegate):
    """Bordure gauche accent (3px) sur la ligne marquée recommandée."""

    def paint(self, painter, option, index) -> None:
        if index.data(_RECOMMENDED_ROLE) == "true":
            from PySide6.QtGui import QColor
            from .tokens import tokens as _tokens
            theme = getattr(self.parent(), "_theme", "dark")
            painter.fillRect(option.rect.left(), option.rect.top(), 3, option.rect.height(), QColor(_tokens(theme)["accent"]))
        super().paint(painter, option, index)

ROW_HEIGHT = 56


class NumericTableItem(QTableWidgetItem):
    """Item de table trie sur la valeur numerique de UserRole, pas sur le texte
    affiche : evite le tri lexicographique ("97" > "864" en texte)."""

    def __lt__(self, other) -> bool:
        a = self.data(Qt.ItemDataRole.UserRole)
        b = other.data(Qt.ItemDataRole.UserRole)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a < b
        return super().__lt__(other)


_TIER_RANK = {"4k": 3, "1080p": 2, "720p": 1, "other": 0}


class QualityTableItem(QTableWidgetItem):
    """Item de la colonne qualité : aucun texte peint (le chip cellWidget affiche seul le
    badge — un texte d'item sous le chip produirait des caractères parasites superposés).
    Tri sur UserRole = chaîne qualité, par rang de tier 4k > 1080p > 720p > autre."""

    def __lt__(self, other) -> bool:
        a = str(self.data(Qt.ItemDataRole.UserRole) or "")
        b = str(other.data(Qt.ItemDataRole.UserRole) or "")
        ra, rb = _TIER_RANK.get(quality_tier(a), 0), _TIER_RANK.get(quality_tier(b), 0)
        if ra != rb:
            return ra < rb
        return a.lower() < b.lower()


class RowWidget(QWidget):
    def __init__(
        self,
        title: str,
        subtitle: str = "",
        meta: str = "",
        icon: QIcon | QPixmap | None = None,
        icon_size: int = 44,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setMinimumHeight(ROW_HEIGHT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(12)

        if icon is not None:
            self.icon_label = QLabel()
            if isinstance(icon, QPixmap):
                icon = QIcon(icon)
            self.icon_label.setPixmap(icon.pixmap(QSize(icon_size, icon_size)))
            self.icon_label.setFixedSize(icon_size + 4, icon_size + 4)
            layout.addWidget(self.icon_label)

        text_col = QVBoxLayout()
        text_col.setSpacing(4)
        text_col.setContentsMargins(0, 0, 0, 0)
        # typo fournie par le QSS (#rowTitle/#rowSubtitle/#rowMeta dans theme.py)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("rowTitle")
        text_col.addWidget(self.title_label)
        if subtitle:
            self.subtitle_label = QLabel(subtitle)
            self.subtitle_label.setObjectName("rowSubtitle")
            text_col.addWidget(self.subtitle_label)
        layout.addLayout(text_col, 1)

        if meta:
            self.meta_label = QLabel(meta)
            self.meta_label.setObjectName("rowMeta")
            self.meta_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            layout.addWidget(self.meta_label)


# --- Grille de résultats torrents : fonctions pures (testables sans UI) ---

SIZE_BUCKETS = ("<500 Mo", "500 Mo-2 Go", ">2 Go")


def quality_tier(quality: str) -> str:
    """Normalise une chaîne qualité en '4k' | '1080p' | '720p' | 'other'."""
    q = (quality or "").lower()
    if "2160" in q or "4k" in q:
        return "4k"
    if "1080" in q:
        return "1080p"
    if "720" in q:
        return "720p"
    return "other"


def seeders_health(seeders: int) -> str:
    """3 états ; seuils alignés avec le chip 'Seeders >= 10' (>=10 = visible)."""
    if seeders >= 100:
        return "ok"
    if seeders >= 10:
        return "warn"
    return "low"


def seeders_per_go(size: int, seeders: int) -> float | None:
    """Densité de seeders par Go (santé du swarm), None si taille inconnue."""
    if not size or size <= 0:
        return None
    return seeders / (size / (1024 ** 3))


def size_bucket(size: int) -> str:
    """Seau de taille pour le filtre combinable (seuils en octets exacts)."""
    b = size or 0
    if b < 500 * (1024 ** 2):
        return SIZE_BUCKETS[0]
    if b <= 2 * (1024 ** 3):
        return SIZE_BUCKETS[1]
    return SIZE_BUCKETS[2]


def filter_streams(streams, text: str = "", exclude: str = "", size_bucket_label: str = "",
                   providers: list | None = None, quality: str = "", min_seeders: int = 0) -> list:
    """Filtre combinable (ET) sur une liste de TorrentResult.

    text/exclude : match insensible à la casse sur le titre ; providers : sources à GARDER ;
    quality : tier ('4k'/'1080p'/'720p') ou sous-chaîne ; min_seeders : seuil plancher.
    """
    out = list(streams)
    t = (text or "").strip().lower()
    x = (exclude or "").strip().lower()
    if t:
        out = [s for s in out if t in (s.title or "").lower()]
    if x:
        out = [s for s in out if x not in (s.title or "").lower()]
    if size_bucket_label:
        out = [s for s in out if size_bucket(s.size) == size_bucket_label]
    if providers:
        out = [s for s in out if s.source in providers]
    if quality:
        ql = quality.lower()
        if quality_tier(quality) != "other":
            out = [s for s in out if quality_tier(s.quality) == quality_tier(quality)]
        else:
            out = [s for s in out if ql in (s.quality or "").lower()]
    if min_seeders:
        out = [s for s in out if (s.seeders or 0) >= min_seeders]
    return out
