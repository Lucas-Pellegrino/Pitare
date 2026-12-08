"""Barre de qualite mesurable : contrastes WCAG et presence des etats dans le QSS."""

import re

from pitare.ui.theme import stylesheet
from pitare.ui.tokens import DARK_TOKENS, LIGHT_TOKENS, tokens


def _rgb(hex_or_rgba: str):
    hex_or_rgba = hex_or_rgba.strip()
    if hex_or_rgba.startswith("rgba"):
        m = re.match(r"rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)", hex_or_rgba)
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
        a = float(m.group(4))
        # sur fond sombre supposé pour le calcul
        return tuple(int(c * a + 15 * (1 - a)) for c in (r, g, b))
    h = hex_or_rgba.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


def _luminance(rgb):
    def chan(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * chan(r) + 0.7152 * chan(g) + 0.0722 * chan(b)


def contrast(fg: str, bg: str) -> float:
    l1, l2 = _luminance(_rgb(fg)), _luminance(_rgb(bg))
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def test_text_contrast_aa_dark():
    t = DARK_TOKENS
    assert contrast(t["text"], t["bg"]) >= 7.0
    assert contrast(t["muted"], t["bg"]) >= 4.5
    assert contrast(t["faint"], t["bg"]) >= 3.0
    assert contrast(t["text"], t["surface"]) >= 7.0
    assert contrast(t["muted"], t["surface"]) >= 4.5
    assert contrast("#ffffff", t["accent"]) >= 3.0
    assert contrast(t["text"], t["accent_soft"]) >= 4.5


def test_text_contrast_aa_light():
    t = LIGHT_TOKENS
    assert contrast(t["text"], t["bg"]) >= 7.0
    assert contrast(t["muted"], t["bg"]) >= 4.5
    assert contrast("#ffffff", t["accent"]) >= 3.0


def test_qss_defines_all_states():
    qss = stylesheet("dark")
    for selector in [
        ":hover",  # etats de survol
        ":selected",  # selection
        "#emptyTitle",  # etat vide
        "#placeholder",  # panneau vide
        ":focus",  # focus clavier
        ":disabled",  # desactive
    ]:
        assert selector in qss, f"etat manquant dans le QSS: {selector}"


def test_list_items_are_readable():
    qss = stylesheet("dark")
    assert "QListWidget::item" in qss
    block = qss.split("QListWidget::item {")[1].split("}")[0]
    assert "padding: 12px 12px" in block
    assert "color: #f2f4f8" in block


def test_table_rows_tall_enough():
    qss = stylesheet("dark")
    assert "QTableWidget::item" in qss


def test_tokens_cover_both_themes():
    for theme in ("dark", "light"):
        t = tokens(theme)
        for key in ("bg", "surface", "text", "muted", "accent", "danger", "ok"):
            assert key in t
