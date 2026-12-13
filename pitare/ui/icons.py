"""Set d'icônes SVG inline, tintables — remplace les emojis dans l'UI.

Style : traits 1.8px, extrémités rondes, viewBox 24x24 (inspiré Lucide/Feather).
Certaines icônes (play, pause, stop, skips) sont pleines (fill) pour rester
lisibles en 16px. `icon()`/`pixmap()` rendent via QSvgRenderer avec la couleur
de trait demandée (recolor par substitution de currentColor).
"""

from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# nom -> (plein (fill) ou non, contenu SVG interne)
ICONS: dict[str, tuple[bool, str]] = {
    "search": (False, '<circle cx="11" cy="11" r="7"/><path d="m20.5 20.5-4.2-4.2"/>'),
    "film": (False, '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/>'),
    "tv": (False, '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M9 21h6M12 18v3"/>'),
    "star": (False, '<path d="m12 3 2.7 5.8 6.3.8-4.6 4.3 1.2 6.1L12 17l-5.6 3 1.2-6.1L3 9.6l6.3-.8Z"/>'),
    "sparkles": (False, '<path d="M12 3.5 13.9 8.6 19 10.5l-5.1 1.9L12 17.5l-1.9-5.1L5 10.5l5.1-1.9Z"/><path d="m18.5 15 .8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8Z"/>'),
    "download": (False, '<path d="M12 3v12"/><path d="m7 10.5 5 5 5-5"/><path d="M4 21h16"/>'),
    "clock": (False, '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>'),
    "bookmark": (False, '<path d="M6.5 3.5h11a1 1 0 0 1 1 1V21l-6.5-4.2L5.5 21V4.5a1 1 0 0 1 1-1Z"/>'),
    "heart": (False, '<path d="M12 20.5S3.5 15.4 3.5 9.3A4.6 4.6 0 0 1 12 6.7a4.6 4.6 0 0 1 8.5 2.6c0 6.1-8.5 11.2-8.5 11.2Z"/>'),
    "play": (True, '<path d="M7.5 4.8v14.4a.6.6 0 0 0 .9.5l11.6-7.2a.6.6 0 0 0 0-1L8.4 4.3a.6.6 0 0 0-.9.5Z"/>'),
    "pause": (True, '<rect x="6" y="4.5" width="4" height="15" rx="1.2"/><rect x="14" y="4.5" width="4" height="15" rx="1.2"/>'),
    "stop": (True, '<rect x="5.5" y="5.5" width="13" height="13" rx="2.5"/>'),
    "skip-back": (True, '<rect x="5" y="5" width="2.6" height="14" rx="1"/><path d="M19 5.8v12.4a.6.6 0 0 1-.9.5l-9.2-6.2a.6.6 0 0 1 0-1L18.1 5.3a.6.6 0 0 1 .9.5Z"/>'),
    "skip-fwd": (True, '<rect x="16.4" y="5" width="2.6" height="14" rx="1"/><path d="M5 5.8v12.4a.6.6 0 0 0 .9.5l9.2-6.2a.6.6 0 0 0 0-1L5.9 5.3A.6.6 0 0 0 5 5.8Z"/>'),
    "volume": (False, '<path d="M11 5 6.5 9H3.5v6h3L11 19Z"/><path d="M14.5 9.5a4 4 0 0 1 0 5"/><path d="M17 7a8 8 0 0 1 0 10"/>'),
    "maximize": (False, '<path d="M8 3.5H5.5a2 2 0 0 0-2 2V8M16 3.5h2.5a2 2 0 0 1 2 2V8M8 20.5H5.5a2 2 0 0 1-2-2V16M16 20.5h2.5a2 2 0 0 0 2-2V16"/>'),
    "minimize": (False, '<path d="M5 12h14"/>'),
    "restore": (False, '<rect x="8.5" y="8.5" width="12" height="12" rx="2"/><path d="M15.5 8.5V6a2 2 0 0 0-2-2h-8a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2.5"/>'),
    "list": (False, '<path d="M9 6h11M9 12h11M9 18h11"/><path d="M4.5 6h.01M4.5 12h.01M4.5 18h.01" stroke-width="2.6"/>'),
    "settings": (False, '<path d="M4 7.5h9M17.5 7.5H20M4 16.5h3.5M12 16.5h8"/><circle cx="15" cy="7.5" r="2.2"/><circle cx="9.5" cy="16.5" r="2.2"/>'),
    "x": (False, '<path d="m6 6 12 12M18 6 6 18"/>'),
    "check": (False, '<path d="m4.5 12.5 5 5L19.5 6.5"/>'),
    "alert": (False, '<path d="M12 4 2.8 19.5h18.4Z"/><path d="M12 10v4.2"/><path d="M12 17.3h.01" stroke-width="2.4"/>'),
    "info": (False, '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5"/><path d="M12 7.8h.01" stroke-width="2.4"/>'),
    "arrow-left": (False, '<path d="M19 12H5"/><path d="m11 6-6 6 6 6"/>'),
    "arrow-right": (False, '<path d="M5 12h14"/><path d="m13 6 6 6-6 6"/>'),
    "chevron-left": (False, '<path d="m14.5 5.5-6.5 6.5 6.5 6.5"/>'),
    "chevron-right": (False, '<path d="m9.5 5.5 6.5 6.5-6.5 6.5"/>'),
    "chevron-down": (False, '<path d="m5.5 9.5 6.5 6.5 6.5-6.5"/>'),
    "grid": (False, '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>'),
    "filter": (False, '<path d="M4 5h16l-6.2 7.3v5.2L10.2 20v-7.7Z"/>'),
    "loader": (False, '<path d="M12 3.5a8.5 8.5 0 1 0 8.5 8.5"/>'),
    "drop": (False, '<path d="M12 3.5s6 6.8 6 11a6 6 0 0 1-12 0c0-4.2 6-11 6-11Z"/>'),
}


def svg(name: str, color: str, size: int = 24) -> str:
    """SVG complet 24x24 rendu à `size`, recoloré avec `color`."""
    if name not in ICONS:
        raise KeyError(f"icône inconnue: {name}")
    filled, inner = ICONS[name]
    if filled:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="{size}" height="{size}" '
            f'fill="{color}" stroke="none">{inner}</svg>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="{size}" height="{size}" '
        f'fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{inner}</svg>'
    )


def pixmap(name: str, size: int = 24, color: str = "#FFFFFF") -> QPixmap:
    renderer = QSvgRenderer(QByteArray(svg(name, color, size).encode("utf-8")))
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    renderer.render(painter)
    painter.end()
    return pix


def icon(name: str, size: int = 24, color: str = "#FFFFFF") -> QIcon:
    return QIcon(pixmap(name, size, color))
