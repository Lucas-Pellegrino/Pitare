"""Carte média v2 (compose_card) : chip qualité en pilule sombre, titre avec ombre."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QImage, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from pitare.ui.thumbnails import CARD_SIZE, allowed_thumb_url, compose_card, placeholder_pixmap  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_compose_card_size_and_content(app):
    card = compose_card(QPixmap(), "Un titre de film assez long pour être élidé", "1080p")
    assert card.size() == CARD_SIZE
    img = card.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    opaque = sum(
        1
        for x in range(img.width())
        for y in range(img.height())
        if img.pixelColor(x, y).alpha() > 0
    )
    assert opaque > CARD_SIZE.width() * CARD_SIZE.height() * 0.9  # carte pleine


def test_compose_card_progress_bar(app):
    from PySide6.QtGui import QColor
    card = compose_card(QPixmap(), "Film", "1080p", progress=0.42)
    img = card.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    # barre de progression en bas de la carte : pixels accent (#4F46E5) sur ~42% de la largeur
    y = img.height() - 3
    accent = QColor("#4F46E5")
    filled = sum(
        1 for x in range(img.width())
        if img.pixelColor(x, y).alpha() > 200
        and abs(img.pixelColor(x, y).red() - accent.red()) < 40
        and abs(img.pixelColor(x, y).green() - accent.green()) < 40
        and abs(img.pixelColor(x, y).blue() - accent.blue()) < 40
    )
    ratio = filled / img.width()
    assert 0.30 < ratio < 0.55  # ~42% de la largeur coloriés


def test_compose_card_no_progress_by_default(app):
    from PySide6.QtGui import QColor
    card = compose_card(QPixmap(), "Film", "1080p")
    img = card.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    y = img.height() - 3
    accent = QColor("#4F46E5")
    filled = sum(
        1 for x in range(img.width())
        if img.pixelColor(x, y).alpha() > 200
        and abs(img.pixelColor(x, y).red() - accent.red()) < 40
        and abs(img.pixelColor(x, y).green() - accent.green()) < 40
        and abs(img.pixelColor(x, y).blue() - accent.blue()) < 40
    )
    assert filled < img.width() * 0.05  # pas de barre sans progress


def _zone_blanc(img, x0, y0, x1, y1) -> int:
    """Compte les pixels blanc pur (alpha 255) dans une zone — le texte du chip."""
    n = 0
    for x in range(x0, x1):
        for y in range(y0, y1):
            c = img.pixelColor(x, y)
            if c.alpha() == 255 and c.red() > 240 and c.green() > 240 and c.blue() > 240:
                n += 1
    return n


def test_compose_card_chip_texte_blanc_en_haut_droite(app):
    card = compose_card(QPixmap(), "Titre", "2160p")
    img = card.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    # zone du chip (pilule haut-droite) : le texte "2160p" y est peint en blanc pur
    assert _zone_blanc(img, CARD_SIZE.width() - 70, 8, CARD_SIZE.width() - 6, 32) > 5


def test_compose_card_sans_qualite_pas_de_chip(app):
    card = compose_card(QPixmap(), "Titre", "")
    img = card.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    # sans chip, aucun pixel blanc pur opaque dans le coin haut-droite
    # (les initiales du placeholder sont en alpha 220, pas 255)
    assert _zone_blanc(img, CARD_SIZE.width() - 70, 8, CARD_SIZE.width() - 6, 32) == 0


def test_placeholder_deterministe(app):
    a = placeholder_pixmap("Dune", CARD_SIZE)
    b = placeholder_pixmap("Dune", CARD_SIZE)
    assert a.toImage() == b.toImage()  # même hash -> même dégradé


def test_allowed_thumb_url_whitelist():
    """Seuls les hottes connus (TMDB, AniList) en HTTPS sont telecharges."""
    assert allowed_thumb_url("https://image.tmdb.org/t/p/w342/abc.jpg")
    assert allowed_thumb_url("https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/x.jpg")
    assert not allowed_thumb_url("http://image.tmdb.org/t/p/w342/abc.jpg")  # pas de HTTP
    assert not allowed_thumb_url("https://evil.example.com/x.jpg")  # hote inconnu
    assert not allowed_thumb_url("https://image.tmdb.org.evil.com/x.jpg")  # sous-domaine malveillant
    assert not allowed_thumb_url("file:///etc/passwd")
    assert not allowed_thumb_url("https://127.0.0.1:65220/api/stream/x")  # pas le daemon en interne
    assert not allowed_thumb_url("not a url")
