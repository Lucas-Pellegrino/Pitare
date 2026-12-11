"""Chrome Windows 11 natif via DWM : coins arrondis (DWMWCP_ROUND) + Mica optionnel.

No-op propre hors Windows / hors Windows 11 (build < 22000) / en test offscreen.
Mica n'est appliqué que si `mica=True` (setting win11_mica, off par défaut) : il faut
alors un fond de fenêtre translucide pour être visible.
"""

from __future__ import annotations

import ctypes
import sys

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


def apply_win11_chrome(hwnd: int, mica: bool = False) -> bool:
    """Coins arrondis natifs (+ Mica si demandé). True si les coins ont été appliqués."""
    dwm = _dwmapi()
    if dwm is None or not is_win11() or not hwnd:
        return False
    from ctypes import wintypes

    hwnd = wintypes.HWND(hwnd)
    rc = dwm.DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(ctypes.c_int(DWMWCP_ROUND)), 4)
    if rc != 0:
        return False
    if mica:
        dwm.DwmSetWindowAttribute(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(ctypes.c_int(2)), 4)
    return True
