"""Tokens de design centraux (couleurs, rayons, espacements, typographie).

Toute la feuille de style est generee a partir de ces tokens pour garder
une coherence parfaite entre les vues.
"""

SPACING = 8
RADII = {"sm": 6, "md": 10, "lg": 16, "xl": 20}
TYPE = {"title": 20, "section": 15, "body": 13, "caption": 11}

DARK_TOKENS = {
    "bg": "#14151a",
    "bg_sidebar": "#101116",
    "bg_surface": "#1c1e25",
    "bg_surface_alt": "#21242d",
    "bg_input": "#23262f",
    "border": "#2e323d",
    "border_strong": "#3d414d",
    "text": "#e8e9ee",
    "text_muted": "#9aa0ae",
    "text_faint": "#5d626e",
    "accent": "#5b8def",
    "accent_hover": "#4a7de0",
    "accent_soft": "#262c3d",
    "danger": "#c05555",
    "danger_hover": "#d06060",
    "ok": "#3fae6a",
}

LIGHT_TOKENS = {
    "bg": "#f4f5f8",
    "bg_sidebar": "#eceef3",
    "bg_surface": "#ffffff",
    "bg_surface_alt": "#f0f2f6",
    "bg_input": "#ffffff",
    "border": "#d8dbe2",
    "border_strong": "#c3c7d1",
    "text": "#1c1e24",
    "text_muted": "#5a5f6b",
    "text_faint": "#9298a4",
    "accent": "#5b8def",
    "accent_hover": "#4a7de0",
    "accent_soft": "#e3ecfd",
    "danger": "#c05555",
    "danger_hover": "#d06060",
    "ok": "#3fae6a",
}


def tokens(theme: str, accent: str = "#5b8def") -> dict:
    base = DARK_TOKENS if theme == "dark" else LIGHT_TOKENS
    merged = dict(base)
    merged["accent"] = accent
    merged["accent_hover"] = accent
    return merged
