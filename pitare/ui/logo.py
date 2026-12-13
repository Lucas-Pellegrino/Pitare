"""Logo vectoriel Pitare embarque (SVG) + Loader anime global.

Le logo est lu depuis assets/logo/pitare-mark.svg (embarque dans l'exe via pitare.spec),
les stops de son degrade sont remplaces au runtime par la couleur d'accent :
un seul point de verite pour la couleur. Rendu via QSvgRenderer a taille x dpr (HiDPI).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QFont, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ..i18n import tr
from ..resources import bundled_resource
from .tokens import ACCENT, _shade

_REPO_ROOT = Path(__file__).resolve().parents[2]
_MARK_REL = "assets/logo/pitare-mark.svg"
# stops du degrade dans pitare-mark.svg (ids accentStopPrimary / accentStopLight)
_PRIMARY_FIXED = "#8B5CF6"
_LIGHT_FIXED = "#38BDF8"


def logo_svg_path() -> str:
    """Chemin du SVG du mark : sys._MEIPASS (exe PyInstaller) ou racine du repo (source)."""
    bundled = bundled_resource(_MARK_REL)
    if bundled:
        return bundled
    return str(_REPO_ROOT / _MARK_REL)


@lru_cache(maxsize=16)
def logo_svg(accent: str, accent_light: str | None = None) -> str:
    """SVG du mark avec la couleur d'accent injectee dans le degrade."""
    if accent_light is None:
        accent_light = _shade(accent, 0.35)
    with open(logo_svg_path(), encoding="utf-8") as f:
        svg = f.read()
    return svg.replace(_PRIMARY_FIXED, accent).replace(_LIGHT_FIXED, accent_light)


def logo_pixmap(size: int, accent: str, dpr: float = 1.0) -> QPixmap:
    """Logo rendu dans un QPixmap de size*dpr pixels (devicePixelRatio = dpr)."""
    renderer = QSvgRenderer(QByteArray(logo_svg(accent).encode("utf-8")))
    pm = QPixmap(int(round(size * dpr)), int(round(size * dpr)))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    renderer.render(p, QRectF(0, 0, size, size))
    p.end()
    return pm


class LogoWidget(QWidget):
    """Logo Pitare (mark SVG) a taille fixe, recolorable via set_accent().

    with_wordmark=True ajoute le nom en texte a cote (tr('app.title'), Segoe UI
    Variable Bold, letter-spacing via QFont.setLetterSpacing — le QSS ne le gere pas).
    """

    def __init__(self, size: int = 24, accent: str = ACCENT[600],
                 with_wordmark: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._size = size
        self._accent = accent
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self._label = QLabel(self)
        lay.addWidget(self._label)
        if with_wordmark:
            wm = QLabel(tr("app.title"), self)
            f = wm.font()
            f.setFamily("Segoe UI Variable")
            f.setBold(True)
            f.setPixelSize(max(8, int(size * 0.55)))
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.5)
            wm.setFont(f)
            lay.addWidget(wm)
        self._render()

    def _render(self) -> None:
        dpr = self.devicePixelRatioF() or 1.0
        self._label.setPixmap(logo_pixmap(self._size, self._accent, dpr))
        self.setFixedSize(self._label.sizeHint().width(), self._size)

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self._render()

    def accent(self) -> str:
        return self._accent

    def pixmap(self):
        return self._label.pixmap()
