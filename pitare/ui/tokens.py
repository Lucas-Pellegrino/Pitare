"""Tokens de design centraux v3 — direction "Nocturne" (ciné dark premium).

Échelles contraintes (refactoring-ui) : gris 50→950, accent indigo, type/spacing/radii
fixes, 5 niveaux d'élévation. Palette validée WCAG AA 4.5:1 (tests/test_design_tokens.py).
Voir docs/DESIGN.md et docs/superpowers/plans/2026-12-09-visual-redesign.md.
"""

SPACING_SCALE = [4, 8, 12, 16, 24, 32, 48, 64]

# Espacements nommés (grille 4px) : les vues utilisent UNIQUEMENT ces constantes
# (setSpacing / setContentsMargins) — plus de valeur magique hors grille.
SPACE = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "xxl": 32, "xxxl": 48}

TYPE_SCALE = [12, 13, 14, 16, 18, 20, 24, 30]
TYPE = {"caption": 12, "body": 13, "subtitle": 14, "meta": 16, "section": 18, "title": 24, "hero": 30}

RADII = {"sm": 6, "md": 10, "lg": 14, "card": 16, "xl": 20}

# 5 niveaux d'élévation (ombres) : de "à peine soulevé" (bouton) à "modale" (dialogue).
ELEVATIONS = [
    {"blur": 2, "y": 1, "alpha": 51},     # 0 — bouton
    {"blur": 12, "y": 4, "alpha": 64},    # 1 — dropdown / menu
    {"blur": 24, "y": 8, "alpha": 77},    # 2 — carte au survol
    {"blur": 24, "y": 4, "alpha": 89},    # 3 — mini-lecteur
    {"blur": 48, "y": 16, "alpha": 115},  # 4 — dialogue / toast
]

OPACITY = {"border": 0.07, "border_strong": 0.14, "overlay": 0.72, "disabled": 0.45}

# Gris bleutés 50 (clair) → 950 (foncé) ; l'UI dark consomme les teintes foncées.
GRAY_DARK = {
    50: "#F7F9FC", 100: "#E9EDF4", 200: "#C6CEDC", 300: "#98A3B8", 400: "#7C88A1",
    500: "#5A6579", 600: "#46536E", 700: "#232B3D", 800: "#1A2030", 900: "#0E1117", 950: "#0A0C10",
}
GRAY_LIGHT = {
    50: "#F6F7F9", 100: "#EEF0F4", 200: "#E2E5EB", 300: "#C9CED8", 400: "#9AA3B2",
    500: "#6B7280", 700: "#3A4150", 900: "#171B24", 950: "#10131A",
}
# Accent indigo : 600 = bouton (blanc dessus ≥ 4.5:1), 400 = texte accent sur fond sombre.
ACCENT = {400: "#818CF8", 500: "#6366F1", 600: "#4F46E5", 700: "#4338CA", 800: "#3730A3"}

DARK_TOKENS = {
    "bg": GRAY_DARK[950],
    "bg_rail": GRAY_DARK[900],
    "surface": GRAY_DARK[800],
    "surface_2": GRAY_DARK[700],
    "input": GRAY_DARK[700],
    "border": "rgba(255,255,255,0.07)",
    "border_strong": "rgba(255,255,255,0.14)",
    "text": GRAY_DARK[50],
    "muted": GRAY_DARK[300],
    "faint": GRAY_DARK[400],
    "accent": ACCENT[600],
    "accent_hover": ACCENT[500],
    "accent_soft": "rgba(99,102,241,0.14)",
    "accent_text": ACCENT[400],
    "danger": "#DC2626",  # blanc dessus : 4.83:1 (WCAG AA)
    "danger_hover": "#B91C1C",
    "ok": "#34D399",
    "warn": "#FBBF24",
}

LIGHT_TOKENS = {
    "bg": GRAY_LIGHT[50],
    "bg_rail": GRAY_LIGHT[100],
    "surface": "#FFFFFF",
    "surface_2": GRAY_LIGHT[100],
    "input": "#FFFFFF",
    "border": "rgba(16,19,26,0.08)",
    "border_strong": "rgba(16,19,26,0.16)",
    "text": GRAY_LIGHT[950],
    "muted": GRAY_LIGHT[500],
    "faint": GRAY_LIGHT[500],
    "accent": ACCENT[700],
    "accent_hover": ACCENT[800],
    "accent_soft": "rgba(67,56,202,0.10)",
    "accent_text": ACCENT[700],
    "danger": "#DC2626",
    "danger_hover": "#B91C1C",
    "ok": "#059669",
    "warn": "#D97706",
}


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c))):02X}" for c in rgb)


def _shade(hex_color: str, f: float) -> str:
    """f > 0 éclaircit vers le blanc, f < 0 assombrit vers le noir."""
    r, g, b = _hex_to_rgb(hex_color)
    if f >= 0:
        return _rgb_to_hex((r + (255 - r) * f, g + (255 - g) * f, b + (255 - b) * f))
    return _rgb_to_hex((r * (1 + f), g * (1 + f), b * (1 + f)))


def _rgba(hex_color: str, alpha: float) -> str:
    r, g, b = _hex_to_rgb(hex_color)
    return f"rgba({r},{g},{b},{alpha})"


def tokens(theme: str, accent: str | None = None) -> dict:
    """Tokens du thème, avec accent personnalisable (settings.accent_color).

    Sans accent fourni, on retombe sur l'accent indigo de la palette (AA 4.5:1).
    """
    base = DARK_TOKENS if theme == "dark" else LIGHT_TOKENS
    merged = dict(base)
    if accent:
        merged["accent"] = accent
        # hover : plus lumineux en dark, plus foncé en light ; soft = aplats de sélection
        merged["accent_hover"] = _shade(accent, 0.10 if theme == "dark" else -0.08)
        merged["accent_soft"] = _rgba(accent, 0.14 if theme == "dark" else 0.10)
        merged["accent_text"] = _shade(accent, 0.20) if theme == "dark" else accent
    return merged
