"""Tokens de design centraux v2 (contraste WCAG AA, grille 8px). Voir docs/DESIGN.md."""

SPACING = 8
RADII = {"sm": 6, "md": 10, "lg": 14, "xl": 18}
TYPE = {"caption": 11, "body": 13, "subtitle": 15, "section": 18, "title": 24}

DARK_TOKENS = {
    "bg": "#0f1115",
    "bg_rail": "#0b0c10",
    "surface": "#171a21",
    "surface_2": "#1e222c",
    "input": "#20242e",
    "border": "rgba(255,255,255,0.08)",
    "border_strong": "rgba(255,255,255,0.16)",
    "text": "#f2f4f8",
    "muted": "#9aa3b2",
    "faint": "#6b7280",
    "accent": "#6c8cff",
    "accent_hover": "#5b7cf5",
    "accent_soft": "rgba(108,140,255,0.16)",
    "danger": "#e5484d",
    "danger_hover": "#f05a5f",
    "ok": "#30a46c",
}

LIGHT_TOKENS = {
    "bg": "#f4f5f8",
    "bg_rail": "#eceef3",
    "surface": "#ffffff",
    "surface_2": "#f0f2f6",
    "input": "#ffffff",
    "border": "rgba(15,17,21,0.10)",
    "border_strong": "rgba(15,17,21,0.18)",
    "text": "#16181d",
    "muted": "#5a6270",
    "faint": "#8a919e",
    "accent": "#4a6cf7",
    "accent_hover": "#3d5ce6",
    "accent_soft": "rgba(74,108,247,0.12)",
    "danger": "#d33d42",
    "danger_hover": "#e04a4f",
    "ok": "#238551",
}


def tokens(theme: str, accent: str = "#6c8cff") -> dict:
    base = DARK_TOKENS if theme == "dark" else LIGHT_TOKENS
    merged = dict(base)
    merged["accent"] = accent
    return merged
