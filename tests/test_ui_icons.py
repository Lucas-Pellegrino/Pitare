"""Rendu des icônes SVG inline : chaque icône produit des pixels non transparents
et le recolor fonctionne (la couleur demandée domine)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from pitare.ui.icons import ICONS, icon, pixmap  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _opaque_pixels(pix) -> int:
    img = pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    n = 0
    for x in range(img.width()):
        for y in range(img.height()):
            if img.pixelColor(x, y).alpha() > 0:
                n += 1
    return n


def test_all_icons_render_non_empty(app):
    assert len(ICONS) >= 16
    for name in ICONS:
        pix = pixmap(name, 24, "#FFFFFF")
        assert not pix.isNull(), name
        assert _opaque_pixels(pix) > 8, f"icône {name} rendue vide"


def test_icon_recolor_dominates(app):
    pix = pixmap("play", 24, "#FF0000")
    img = pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    reds = 0
    for x in range(img.width()):
        for y in range(img.height()):
            c = img.pixelColor(x, y)
            if c.alpha() > 0 and c.red() > 180 and c.green() < 90:
                reds += 1
    assert reds > 10, "l'icône play n'est pas recolorée en rouge"


def test_icon_returns_qicon(app):
    ic = icon("search", 18, "#98A3B8")
    assert not ic.isNull()
    assert not ic.pixmap(18, 18).isNull()


def test_unknown_icon_raises(app):
    with pytest.raises(KeyError):
        pixmap("n-existe-pas", 24, "#FFFFFF")


def test_all_icons_uniform_stroke_and_round_caps():
    """Audit iconographie 2026 : un seul poids de trait (1.8px, les points peuvent monter
    à 2.4/2.6 pour rester visibles), extrémités rondes, grille 24 — jamais de mélange."""
    import re

    from pitare.ui.icons import ICONS, svg

    for name in ICONS:
        s = svg(name, "#FFFFFF", 24)
        assert 'viewBox="0 0 24 24"' in s, name
        if 'stroke="none"' in s:  # icône pleine (play/pause/stop/skips) : pas de trait
            continue
        assert 'stroke-linecap="round"' in s and 'stroke-linejoin="round"' in s, name
        assert 'stroke-width="1.8"' in s, name
        # surcharges autorisées : uniquement les points (h.01) à 2.4/2.6
        for m in re.finditer(r'stroke-width="([\d.]+)"', s):
            assert m.group(1) in ("1.8", "2.4", "2.6"), f"{name}: stroke-width {m.group(1)}"
