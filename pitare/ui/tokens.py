"""Tokens de design centraux v3 — direction "Nocturne" (ciné dark premium).

Échelles contraintes (refactoring-ui) : gris 50→950, accent indigo, type/spacing/radii
fixes, 5 niveaux d'élévation. Palette validée WCAG AA 4.5:1 (tests/test_design_tokens.py).
Voir docs/DESIGN.md et docs/superpowers/plans/2026-12-09-visual-redesign.md.
"""

SPACING_SCALE = [4, 8, 12, 16, 24, 32, 48, 64]

# Espacements nommés (grille 4px) : les vues utilisent UNIQUEMENT ces constantes
# (setSpacing / setContentsMargins) — plus de valeur magique hors grille.
SPACE = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "xxl": 32, "xxxl": 48}

# Durées de motion (ms) — recherche 2026 : micro-interactions 150–300 ms, ease-out
# entrée / ease-in sortie ; popovers 220/160 ; shimmer skeleton 1.5–2 s. Le easing se fait
# en code (QPropertyAnimation), le QSS ne gère que la durée.
MOTION = {"fast": 120, "base": 180, "slow": 260, "pop_in": 220, "pop_out": 160, "shimmer": 1800}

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
    "surface_highlight": "rgba(255,255,255,0.06)",  # highlight de bord haut des surfaces surélevées (dark)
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


def _mix(hex_a: str, hex_b: str, f: float) -> str:
    """Mélange RGB : f = part de hex_b (0 -> hex_a, 1 -> hex_b)."""
    r1, g1, b1 = _hex_to_rgb(hex_a)
    r2, g2, b2 = _hex_to_rgb(hex_b)
    return _rgb_to_hex((r1 + (r2 - r1) * f, g1 + (g2 - g1) * f, b1 + (b2 - b1) * f))


def parse_rgba(s: str) -> tuple[int, int, int, float]:
    """Parse "rgba(r,g,b,a)" -> (r, g, b, a)."""
    parts = s[len("rgba("):-1].split(",")
    return int(parts[0]), int(parts[1]), int(parts[2]), float(parts[3])


def _luminance(hex_color: str):
    def chan(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = _hex_to_rgb(hex_color)
    return 0.2126 * chan(r) + 0.7152 * chan(g) + 0.0722 * chan(b)


def contrast_ratio(fg: str, bg: str) -> float:
    """Rapport de contraste WCAG entre deux couleurs hex (1..21)."""
    l1, l2 = _luminance(fg), _luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _hex_to_oklch(h: str) -> tuple[float, float, float]:
    """hex -> (L, C, H) OKLCH (sRGB, D65). L et C perceptuellement uniformes."""
    import math

    r, g, b = (c / 255 for c in _hex_to_rgb(h))
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    l = 0.4122214708 * lin[0] + 0.5363325363 * lin[1] + 0.0514459929 * lin[2]
    m = 0.2119034982 * lin[0] + 0.6806995451 * lin[1] + 0.1073969566 * lin[2]
    s = 0.0883024619 * lin[0] + 0.2817188376 * lin[1] + 0.6299787005 * lin[2]
    l_, m_, s_ = (x ** (1 / 3) for x in (l, m, s))
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b2 = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    C = math.hypot(a, b2)
    H = math.degrees(math.atan2(b2, a)) % 360
    return L, C, H


def _oklch_to_hex(L: float, C: float, H: float) -> str:
    import math

    h = math.radians(H)
    a, b = C * math.cos(h), C * math.sin(h)
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = (x ** 3 for x in (l_, m_, s_))
    r = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    b2 = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    out = []
    for c in (r, g, b2):
        c = 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
        out.append(max(0, min(255, round(c * 255))))
    return _rgb_to_hex(tuple(out))


def derive_accent(accent: str, theme: str = "dark") -> dict:
    """Dérivés OKLCH d'une accent custom (settings.accent_color) — W3C Design Tokens 2026 :
    hover/soft/text dérivés de la base par L/C, pas par mélange RGB (moins boueux).

    dark (seul thème depuis 2026-12-13, le clair est supprimé) : hover = L+0.06 ;
    accent_text = L remonté (chroma clampée à 0.13) jusqu'à contraste >= 4.5:1
    sur le fond sombre ; soft = rgba(base, 0.14).
    """
    L, C, H = _hex_to_oklch(accent)
    hover = _oklch_to_hex(min(0.97, L + 0.06), C, H)
    soft = _rgba(accent, 0.14)
    tl, tc = min(0.85, L + 0.28), min(C, 0.13)
    text = _oklch_to_hex(tl, tc, H)
    while contrast_ratio(text, DARK_TOKENS["bg"]) < 4.5 and tl < 0.97:
        tl += 0.02
        text = _oklch_to_hex(tl, tc, H)
    return {"accent": accent, "accent_hover": hover, "accent_soft": soft, "accent_text": text}


def tokens(theme: str = "dark", accent: str | None = None, mica: bool = False) -> dict:
    """Tokens du thème dark (seul thème depuis 2026-12-13 : le clair est supprimé,
    toute valeur != "dark" est normalisée), avec accent personnalisable (settings.accent_color).

    Sans accent fourni, on retombe sur l'accent indigo de la palette (AA 4.5:1).
    Fond fenêtre en DÉGRADÉ linéaire vertical : `win_grad_top` (haut) = gris sombre
    GRAY_DARK[900] teinté avec la couleur d'accent, `win_grad_bottom` (bas) = quasi-noir
    GRAY_DARK[950]. `mica=True` (Win11 réel uniquement) : alpha 0.92 sur les stops
    (8 % de transparence, le Mica DWM transparaît) + surfaces translucides ; alpha
    JAMAIS 0 (hit-test DWM pixel par pixel des fenêtres WS_EX_LAYERED : alpha 0 =
    click-through vers le bureau). Hors mica : fenêtre opaque (alpha 1.0).
    """
    if theme != "dark":
        theme = "dark"  # thème clair supprimé : dark est le seul thème
    merged = dict(DARK_TOKENS)
    if accent:
        merged.update(derive_accent(accent, theme))
    # stops du dégradé de fond (haut -> bas) ; alpha 0.92 en Mica, 1.0 sinon — jamais 0.
    grad_alpha = 0.92 if mica else 1.0
    grad_top = _mix(GRAY_DARK[900], merged["accent"], 0.14)  # gris sombre teinté accent
    grad_bottom = GRAY_DARK[950]  # quasi-noir
    merged["win_grad_top"] = _rgba(grad_top, grad_alpha)
    merged["win_grad_bottom"] = _rgba(grad_bottom, grad_alpha)
    if mica:
        merged["win_bg"] = _rgba(grad_bottom, grad_alpha)
        merged["bg_rail"] = _rgba(GRAY_DARK[900], 0.72)
        merged["surface"] = _rgba(GRAY_DARK[800], 0.82)
        merged["surface_2"] = _rgba(GRAY_DARK[700], 0.88)
        merged["input"] = _rgba(GRAY_DARK[700], 0.90)
    else:
        merged["win_bg"] = merged["bg"]
    return merged
