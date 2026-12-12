"""Chrome Windows 11 natif via DWM : coins arrondis (DWMWCP_ROUND) + Mica optionnel.

No-op propre hors Windows / hors Windows 11 (build < 22000) / en test offscreen.
Mica n'est appliqué que si `mica=True` (setting win11_mica, off par défaut) : il faut
alors un fond de fenêtre translucide pour être visible.
"""

from __future__ import annotations

import ctypes
import sys

DWMWA_USE_IMMERSIVE_DARK_MODE = 20  # 1 = dark (Mica sombre même avec fond d'écran clair)
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_SYSTEMBACKDROP_TYPE = 38  # 2 = Mica, 3 = Acrylic
DWMWCP_ROUND = 2


def _dwmapi():
    if not sys.platform.startswith("win"):
        return None
    try:
        return ctypes.windll.dwmapi
    except (AttributeError, OSError):
        return None


def is_win11() -> bool:
    if not sys.platform.startswith("win"):
        return False
    try:
        return int(sys.getwindowsversion().build) >= 22000
    except Exception:
        return False


def mica_enabled(settings) -> bool:
    """Mica actif : win32 réel (jamais en offscreen, pour garder les captures stables),
    Windows 11, fenêtre frameless + setting win11_mica."""
    if not sys.platform.startswith("win") or not is_win11():
        return False
    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None and app.platformName() == "offscreen":
            return False
    except Exception:
        pass
    return bool(getattr(settings, "win11_frameless", True)) and bool(getattr(settings, "win11_mica", False))


def apply_win11_chrome(hwnd: int, mica: bool = False, dark: bool = True) -> bool:
    """Coins arrondis natifs (+ Mica si demandé + mode sombre immersif). True si les coins ont été appliqués."""
    dwm = _dwmapi()
    if dwm is None or not is_win11() or not hwnd:
        return False
    from ctypes import wintypes

    hwnd = wintypes.HWND(hwnd)
    rc = dwm.DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(ctypes.c_int(DWMWCP_ROUND)), 4)
    if rc != 0:
        return False
    # Mica sombre en thème dark (sinon fond d'écran clair -> Mica clair -> texte illisible)
    dwm.DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(ctypes.c_int(1 if dark else 0)), 4)
    if mica:
        dwm.DwmSetWindowAttribute(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(ctypes.c_int(2)), 4)
    return True
