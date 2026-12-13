"""Barre de titre custom pour la fenêtre frameless Windows 11.

Zone de drag (HTCAPTION) + boutons min/max/close. Le hit-test natif WM_NCHITTEST est
factorisé en fonction pure `hit_test()` (testée unitairement) ; `MainWindow.nativeEvent`
l'appelle : drag de la fenêtre, resize par les 6 px de bord, double-clic = maximize et
snap layouts Win11 (gérés par le DWM via HTCAPTION).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRect, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from . import icons as ui_icons
from .logo import LogoWidget
from .tokens import tokens

# Constantes Win32 (WM_NCHITTEST)
HTCLIENT = 1
HTCAPTION = 2
HTLEFT = 10
HTRIGHT = 11
HTTOP = 12
HTTOPLEFT = 13
HTTOPRIGHT = 14
HTBOTTOM = 15
HTBOTTOMLEFT = 16
HTBOTTOMRIGHT = 17

WM_NCHITTEST = 0x0084

EDGE = 6  # épaisseur de la zone de resize autour de la fenêtre (px)


def hit_test(px: int, py: int, width: int, height: int,
             title_rect: QRect, btn_rects: list, edge: int = EDGE) -> int:
    """Hit-test pur : bords/coins d'abord (resize), puis zone titre -> HTCAPTION
    (drag + snap + double-clic maximize), boutons -> HTCLIENT, sinon HTCLIENT."""
    if px < edge and py < edge:
        return HTTOPLEFT
    if px >= width - edge and py < edge:
        return HTTOPRIGHT
    if px < edge and py >= height - edge:
        return HTBOTTOMLEFT
    if px >= width - edge and py >= height - edge:
        return HTBOTTOMRIGHT
    if px < edge:
        return HTLEFT
    if px >= width - edge:
        return HTRIGHT
    if py < edge:
        return HTTOP
    if py >= height - edge:
        return HTBOTTOM
    if title_rect.contains(px, py):
        for r in btn_rects:
            if r.contains(px, py):
                return HTCLIENT
        return HTCAPTION
    return HTCLIENT


def physical_to_logical(x: int, y: int, dpr: float) -> tuple[int, int]:
    """Convertit un point PHYSIQUE (pixels ecran natifs, ex. lParam de WM_NCHITTEST)
    en point LOGIQUE Qt (device-independent). Qt6 est per-monitor DPI aware : sans cette
    conversion, tout le hit-test est decale d'un facteur DPR (ex. 1.5 a 150%) et les
    clics/boutons ne tombent pas au bon endroit."""
    if not dpr or dpr <= 0:
        return x, y
    return int(round(x / dpr)), int(round(y / dpr))


class TitleBar(QWidget):
    """Barre de titre custom : logo + nom à gauche (zone drag), contrôles à droite.

    Boutons 46x32 (cible tactile/OS) : min, max/restore, close (hover rouge Win11 #E81123).
    """

    def __init__(self, window, tr, parent=None) -> None:
        super().__init__(parent)
        self._window = window
        self._tr = tr
        self._theme = "dark"
        self.setObjectName("titleBar")
        self.setFixedHeight(40)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 0, 0)
        lay.setSpacing(8)

        self.logo = LogoWidget(size=20, accent=tokens(self._theme)["accent"], parent=self)
        self.logo.setObjectName("titleLogo")
        lay.addWidget(self.logo)
        name = QLabel(tr("app.title"))
        name.setObjectName("titleName")
        lay.addWidget(name)
        lay.addStretch(1)

        self.min_btn = self._mk_btn("minimize", "minBtn", "titlebar.minimize",
                                     lambda: window.showMinimized())
        self.max_btn = self._mk_btn("maximize", "maxBtn", "titlebar.maximize", self._toggle_max)
        self.close_btn = self._mk_btn("x", "closeBtn", "titlebar.close", lambda: window.close())
        for b in (self.min_btn, self.max_btn, self.close_btn):
            lay.addWidget(b)

        # suit l'état de la fenêtre (snap Win+Flèche, double-clic, etc.)
        window.installEventFilter(self)

    def _icon_color(self) -> str:
        return tokens(self._theme)["text"]

    def _mk_btn(self, icon_name: str, obj_name: str, tip_key: str, slot) -> QPushButton:
        b = QPushButton()
        b.setObjectName(obj_name)
        b.setFixedSize(46, 32)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setIcon(ui_icons.icon(icon_name, 16, self._icon_color()))
        b.setToolTip(self._tr(tip_key))
        b.clicked.connect(slot)
        return b

    def _toggle_max(self) -> None:
        w = self._window
        if w.isMaximized():
            w.showNormal()
        else:
            w.showMaximized()
        self._refresh_max_icon()

    def _refresh_max_icon(self) -> None:
        maximized = self._window.isMaximized()
        self.max_btn.setIcon(ui_icons.icon("restore" if maximized else "maximize", 16, self._icon_color()))
        self.max_btn.setToolTip(self._tr("titlebar.restore" if maximized else "titlebar.maximize"))

    def eventFilter(self, obj, event) -> bool:
        if obj is self._window and event.type() == QEvent.Type.WindowStateChange:
            self._refresh_max_icon()
        return super().eventFilter(obj, event)

    def set_theme(self, theme: str, accent: str | None = None) -> None:
        """Recolore les icônes et le logo au changement de thème / d'accent
        (appelé par MainWindow._propagate_theme)."""
        self._theme = theme
        c = self._icon_color()
        self.min_btn.setIcon(ui_icons.icon("minimize", 16, c))
        self.max_btn.setIcon(ui_icons.icon("restore" if self._window.isMaximized() else "maximize", 16, c))
        self.close_btn.setIcon(ui_icons.icon("x", 16, c))
        self.logo.set_accent(accent or tokens(theme)["accent"])
