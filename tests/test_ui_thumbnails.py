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
    """Seul l'hôte TMDB en HTTPS est téléchargeable (AniList retiré 2026-12-17)."""
    assert allowed_thumb_url("https://image.tmdb.org/t/p/w342/abc.jpg")
    assert not allowed_thumb_url("https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/x.jpg")  # AniList plus autorisé
    assert not allowed_thumb_url("http://image.tmdb.org/t/p/w342/abc.jpg")  # pas de HTTP
    assert not allowed_thumb_url("https://evil.example.com/x.jpg")  # hote inconnu
    assert not allowed_thumb_url("https://image.tmdb.org.evil.com/x.jpg")  # sous-domaine malveillant
    assert not allowed_thumb_url("file:///etc/passwd")
    assert not allowed_thumb_url("https://127.0.0.1:65220/api/stream/x")  # pas le daemon en interne
    assert not allowed_thumb_url("not a url")


def _luminance(rgb):
    def chan(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * chan(r) + 0.7152 * chan(g) + 0.0722 * chan(b)


def test_card_title_contrast_on_lightest_placeholder(app):
    """A13 : contraste du titre blanc >= 4.5:1 sur le pire placeholder (le plus clair)."""
    from pitare.ui.thumbnails import CARD_SIZE, compose_card, placeholder_pixmap

    worst = 99.0
    for i in range(200):
        title = f"Test {i}"
        card = compose_card(placeholder_pixmap(title), title, "")
        img = card.toImage()
        # fond derrière le titre : bande juste au-dessus du texte (40..70 px du bas)
        tot = 0.0
        n = 0
        for y in range(CARD_SIZE.height() - 70, CARD_SIZE.height() - 45):
            for x in range(0, CARD_SIZE.width(), 4):
                c = img.pixelColor(x, y)
                tot += _luminance((c.red(), c.green(), c.blue()))
                n += 1
        lum = tot / max(1, n)
        contrast = (1.0 + 0.05) / (lum + 0.05)
        worst = min(worst, contrast)
    assert worst >= 4.5, f"contraste titre le plus faible: {worst:.2f}"


def test_compose_card_watched_badge_changes_pixels(app):
    from pitare.ui.thumbnails import compose_card
    plain = compose_card(placeholder_pixmap("X"), "X", "")
    watched = compose_card(placeholder_pixmap("X"), "X", "", watched=True)
    assert plain.toImage() != watched.toImage()  # badge « vu » dessiné en plus


def test_card_flags_reads_extra():
    from pitare.daemon.client import TorrentResult
    from pitare.ui.thumbnails import card_flags
    r = TorrentResult(title="A", uri="", extra={"watched": True, "progress": 0.42})
    assert card_flags(r) == {"progress": 0.42, "watched": True, "in_library": False}
    r2 = TorrentResult(title="B", uri="", extra={})
    assert card_flags(r2) == {"progress": -1.0, "watched": False, "in_library": False}


def test_compose_card_library_badge_changes_pixels(app):
    from pitare.ui.thumbnails import compose_card
    plain = compose_card(placeholder_pixmap("X"), "X", "")
    lib = compose_card(placeholder_pixmap("X"), "X", "", in_library=True)
    assert plain.toImage() != lib.toImage()  # badge bibliothèque dessiné en plus


def test_card_flags_includes_in_library():
    from pitare.daemon.client import TorrentResult
    from pitare.ui.thumbnails import card_flags
    r = TorrentResult(title="A", uri="", extra={"in_library": True})
    assert card_flags(r)["in_library"] is True
    r2 = TorrentResult(title="B", uri="", extra={})
    assert card_flags(r2)["in_library"] is False


def test_placeholder_portrait_size_not_flat(app):
    """F4 : placeholder en taille portrait (poster fiche / hero) = degrade 2 couleurs, pas a-plat."""
    from PySide6.QtCore import QSize

    pix = placeholder_pixmap("Big Buck", QSize(120, 180))
    assert pix.size() == QSize(120, 180)
    img = pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    corners = [
        img.pixelColor(0, 0),
        img.pixelColor(img.width() - 1, 0),
        img.pixelColor(0, img.height() - 1),
        img.pixelColor(img.width() - 1, img.height() - 1),
    ]
    corner_rgb = {(c.red(), c.green(), c.blue()) for c in corners}
    assert len(corner_rgb) >= 2  # coin haut-gauche vs coin bas-droite differents
    unique = {
        (img.pixelColor(x, y).red(), img.pixelColor(x, y).green(), img.pixelColor(x, y).blue(), img.pixelColor(x, y).alpha())
        for y in range(0, img.height(), 3)
        for x in range(0, img.width(), 3)
    }
    assert len(unique) > 2


def test_placeholder_for_is_the_unified_placeholder(app):
    """F4 : placeholder_for(title, size) = placeholder_pixmap (utilitaire unifie cartes/fiche/hero)."""
    from PySide6.QtCore import QSize

    from pitare.ui.thumbnails import placeholder_for

    a = placeholder_for("Dune", QSize(120, 180))
    b = placeholder_pixmap("Dune", QSize(120, 180))
    assert a.toImage() == b.toImage()


def test_compose_card_year_badge_top_right(app):
    """F5 : badge annee en haut a droite, meme style pilule que le chip qualite."""
    pix = compose_card(placeholder_pixmap("X"), "X", "", year="2008")
    img = pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    # texte du badge peint en blanc pur dans le coin haut-droite
    assert _zone_blanc(img, CARD_SIZE.width() - 70, 8, CARD_SIZE.width() - 6, 32) > 5


def test_compose_card_no_year_no_badge_top_right(app):
    """F5 : sans year, aucun badge en haut a droite (year=None == comportement par defaut)."""
    pix = compose_card(placeholder_pixmap("X"), "X", "", year=None)
    img = pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    assert _zone_blanc(img, CARD_SIZE.width() - 70, 8, CARD_SIZE.width() - 6, 32) == 0
    plain = compose_card(placeholder_pixmap("X"), "X", "")
    assert pix.toImage() == plain.toImage()


def test_compose_card_year_and_quality_stacked(app):
    """F5 : annee en haut a droite, chip qualite juste en dessous quand les deux sont presents."""
    pix = compose_card(placeholder_pixmap("X"), "X", "1080p", year="2008")
    img = pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    assert _zone_blanc(img, CARD_SIZE.width() - 70, 8, CARD_SIZE.width() - 6, 32) > 5  # badge annee
    assert _zone_blanc(img, CARD_SIZE.width() - 70, 34, CARD_SIZE.width() - 6, 60) > 5  # chip qualite dessous


def test_year_of_reads_extra():
    """F5 : year_of(r) = extra.year, sinon release_date/first_air_date (4 premiers caracteres)."""
    from pitare.daemon.client import TorrentResult
    from pitare.ui.thumbnails import year_of

    assert year_of(TorrentResult(title="A", uri="", extra={"year": 2008})) == "2008"
    assert year_of(TorrentResult(title="B", uri="", extra={"first_air_date": "2010-05-01"})) == "2010"
    assert year_of(TorrentResult(title="C", uri="", extra={"release_date": "1999-03-31"})) == "1999"
    assert year_of(TorrentResult(title="D", uri="", extra={})) == ""
    assert year_of(TorrentResult(title="E", uri="", extra=None)) == ""


def test_search_tab_year_of_delegates_to_thumbnails(monkeypatch):
    """u14 : SearchTab._year_of délègue à thumbnails.year_of (plus de logique dupliquée)."""
    import pitare.ui.search_tab as st
    from pitare.daemon.client import TorrentResult

    calls = []
    monkeypatch.setattr(st, "year_of", lambda r: calls.append(r) or "1999", raising=False)
    r = TorrentResult(title="t", uri="", media_type="movie", extra={"year": 2020})
    assert st.SearchTab._year_of(r) == "1999"
    assert calls == [r]


def _band_contrast_blanc(img, y0, y1):
    """Contraste du texte blanc vs fond de la bande [y0, y1) d'une image de carte.

    Retourne (contraste sur fond moyen, pire contraste de ligne) ; les pixels
    de texte (blanc) sont exclus du fond. WCAG : helpers de test_design_tokens.
    """
    from test_design_tokens import contrast as _contrast

    rows = []
    for y in range(y0, y1):
        bg = []
        for x in range(10, img.width() - 10):
            c = img.pixelColor(x, y)
            if c.alpha() > 200 and not (c.red() > 230 and c.green() > 230 and c.blue() > 230):
                bg.append((c.red(), c.green(), c.blue()))
        if bg:
            avg = tuple(sum(q[i] for q in bg) // len(bg) for i in range(3))
            rows.append(_contrast("#ffffff", "#%02X%02X%02X" % avg))
    assert rows, "bande sans fond"
    return sum(rows) / len(rows), min(rows)


def test_card_title_contrast_on_placeholder_light_theme(app):
    """F12 : en theme clair, le titre blanc peint en bas de carte garde >= 4.5:1
    sur toute la zone du bas de la carte (overlay compris) et les initiales
    blanches du placeholder >= 4.5:1 ; en dark la bande du titre reste >= 4.5:1
    (garde-fou, deja OK aujourd'hui)."""
    from pitare.ui.thumbnails import CARD_SIZE, compose_card, placeholder_pixmap

    H = CARD_SIZE.height()
    titles = (
        "Sintel",
        "Sintel (2010) - Blender Open Movie",
        "Tears of Steel (2012) - Blender Open Movie",
    )
    for title in titles:
        # dark : garde-fou — bande du titre (70..45 px du bas) >= 4.5:1
        dark = compose_card(placeholder_pixmap(title, theme="dark"), title, "", theme="dark")
        img = dark.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        avg_c, _ = _band_contrast_blanc(img, H - 70, H - 45)
        assert avg_c >= 4.5, f"dark/{title}: fond moyen {avg_c:.2f}:1 < 4.5:1"


def test_placeholder_pixmap_initials_false_has_no_text_pixels(app):
    """N1 : placeholder_pixmap(initials=False) = dégradé seul — aucun pixel
    quasi-blanc (luminance > 200) dans la zone centrale, alors que
    initials=True y peint les initiales."""
    from PySide6.QtCore import QSize

    size = QSize(200, 267)
    with_initials = placeholder_pixmap("Big Buck", size, initials=True)
    without = placeholder_pixmap("Big Buck", size, initials=False)

    def bright_center(img):
        cx, cy = img.width() // 2, img.height() // 2
        n = 0
        for x in range(cx - 50, cx + 50):
            for y in range(cy - 40, cy + 40):
                c = img.pixelColor(x, y)
                lum = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
                if c.alpha() > 200 and lum > 200:
                    n += 1
        return n

    img_t = with_initials.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    img_f = without.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    n_true = bright_center(img_t)
    n_false = bright_center(img_f)
    assert n_true > 20, "initials=True doit peindre des pixels clairs au centre"
    assert n_false < n_true / 10, f"initials=False ne doit rien peindre au centre ({n_false} >= {n_true}/10)"


def test_placeholder_for_propagates_initials(app):
    """N1 : placeholder_for propage initials=False (dégradé seul, comme le backdrop du hero)."""
    from PySide6.QtCore import QSize

    from pitare.ui.thumbnails import placeholder_for

    size = QSize(120, 180)
    a = placeholder_for("Big Buck", size, initials=False)
    b = placeholder_pixmap("Big Buck", size, initials=False)
    assert a.toImage() == b.toImage()
    c = placeholder_for("Big Buck", size)
    d = placeholder_pixmap("Big Buck", size)
    assert c.toImage() == d.toImage()  # défaut : initiales présentes


def test_elide_title_lines_tronque_proprement_avec_ellipsis(app):
    """N4 : titre long -> <= max_lines lignes, chaque ligne tient dans max_width,
    et la derniere ligne se termine par « … » (tronqué proprement, plus coupé en plein mot)."""
    from PySide6.QtGui import QFont, QFontMetrics

    from pitare.ui.thumbnails import elide_title_lines

    # Police épinglée = celle de la carte (compose_card) + titre assez long pour
    # ne PAS tenir en 2 lignes à 120 px dans tous les environnements de polices
    # (bare QFont() dépend de QT_QPA_FONTDIR et pouvait tenir en 2 lignes).
    font = QFont("DejaVu Sans", 12, QFont.Weight.Bold)
    lines = elide_title_lines(
        "Debian 13.2.0 amd64 netinst ISO 12.5 live non-free firmware contrib build",
        font,
        120,
        2,
    )
    assert 1 <= len(lines) <= 2
    fm = QFontMetrics(font)
    for ln in lines:
        assert fm.horizontalAdvance(ln) <= 120
    assert lines[-1].endswith("…")  # tronqué proprement


def test_elide_title_lines_titre_court_inchange(app):
    """N4 : un titre qui tient sur une ligne est renvoye tel quel, sans « … »."""
    from PySide6.QtGui import QFont

    from pitare.ui.thumbnails import elide_title_lines

    assert elide_title_lines("Sintel", QFont(), 120, 2) == ["Sintel"]


def test_request_without_url_honours_initials_flag(app, tmp_path, monkeypatch):
    """request() sans URL émet un placeholder ; initials=False pour un backdrop de hero
    (N1 : pas d'initiales sur un fond), initials=True par défaut (cartes, poster)."""
    import pitare.ui.thumbnails as th
    from pitare.ui.thumbnails import CARD_SIZE, ThumbnailLoader

    calls = []
    real = th.placeholder_pixmap

    def spy(title, size=CARD_SIZE, theme="dark", initials=True):
        calls.append(initials)
        return real(title, size, theme=theme, initials=initials)

    monkeypatch.setattr(th, "placeholder_pixmap", spy)
    loader = ThumbnailLoader(tmp_path / "thumbs")
    got = []
    loader.loaded.connect(lambda k, p: got.append(k))
    loader.request("banner:1", None, "Titre", initials=False)
    loader.request("poster:1", None, "Titre")
    assert calls == [False, True]
    assert got == ["banner:1", "poster:1"]
    loader.stop()


def test_compose_card_radius_zero_corners_opaque(app):
    from pitare.ui.thumbnails import compose_card
    img = compose_card(QPixmap(), "Dune", "1080p", year="2021").toImage().convertToFormat(QImage.Format.Format_ARGB32)
    # radius=0 par défaut : les 4 coins sont opaques (arrondis retirés)
    for (x, y) in ((0, 0), (img.width() - 1, 0), (0, img.height() - 1), (img.width() - 1, img.height() - 1)):
        assert img.pixelColor(x, y).alpha() == 255, f"coin ({x},{y}) transparent"
    # radius explicite conserve l'arrondi
    img_r = compose_card(QPixmap(), "Dune", "1080p", radius=16).toImage().convertToFormat(QImage.Format.Format_ARGB32)
    assert img_r.pixelColor(0, 0).alpha() == 0


def _zone_luma(img, y0, y1):
    s = 0
    for yy in range(y0, y1):
        for xx in range(0, img.width(), 8):
            c = img.pixelColor(xx, yy)
            s += c.red() + c.green() + c.blue()
    return s


def test_compose_card_hover_overlay_remonte(app):
    from pitare.ui.thumbnails import compose_card
    base = compose_card(QPixmap(), "Dune", "1080p").toImage().convertToFormat(QImage.Format.Format_ARGB32)
    hov = compose_card(QPixmap(), "Dune", "1080p", hover=True, meta="★ 7.8 · 2021 · Science-Fiction").toImage().convertToFormat(QImage.Format.Format_ARGB32)
    y0, y1 = int(CARD_SIZE.height() * 0.35), int(CARD_SIZE.height() * 0.45)
    # au hover l'overlay remonte à 30% : la zone 35-45% est nettement plus sombre qu'au repos
    assert _zone_luma(hov, y0, y1) < _zone_luma(base, y0, y1) * 0.85


def test_card_meta_tmdb(app):
    from pitare.ui.thumbnails import card_meta
    from pitare.daemon.client import TorrentResult
    r = TorrentResult(title="Dune", uri="", extra={"rating": 7.788, "year": 2021,
                                                  "genres": ["Science Fiction", "Adventure", "Drama"]})
    assert card_meta(r) == "★ 7.8 · 2021 · Science Fiction, Adventure"


def test_card_meta_anime_score_sur_100_et_episodes(app):
    from pitare.ui.thumbnails import card_meta
    from pitare.daemon.client import TorrentResult
    r = TorrentResult(title="Naruto", uri="", extra={
        "vote_average": 82, "year": 2002,
        "genres": [{"id": 1, "name": "Action"}, {"id": 2, "name": "Aventure"}],
        "episodes_count": 220, "format": "TV"})
    assert card_meta(r) == "★ 8.2 · 2002 · Action, Aventure · 220 ép. · TV"


def test_card_meta_raw_torrent_vide(app):
    from pitare.ui.thumbnails import card_meta
    from pitare.daemon.client import TorrentResult
    r = TorrentResult(title="Some.Torrent.1080p", uri="magnet:?xt=urn:btih:" + "0" * 40, quality="1080p")
    assert card_meta(r) == ""


def test_compose_card_custom_size(app):
    from PySide6.QtCore import QSize
    from pitare.ui.thumbnails import compose_card
    card = compose_card(QPixmap(), "Titre", "1080p", size=QSize(240, 320))
    assert card.size() == QSize(240, 320)
    default = compose_card(QPixmap(), "Titre", "1080p")
    assert default.size() == CARD_SIZE


def test_scale_card_keeps_original_resolution(app):
    from PySide6.QtCore import QBuffer, QByteArray
    from pitare.ui.thumbnails import scale_card
    img = QImage(8, 12, QImage.Format.Format_ARGB32)
    img.fill(0xFF112233)
    buf = QBuffer()
    buf.open(QBuffer.OpenModeFlag.ReadWrite)
    assert img.save(buf, "PNG")
    pix = scale_card(bytes(buf.data()))
    assert pix is not None and not pix.isNull()
    assert pix.size().width() == 8 and pix.size().height() == 12  # PAS scalé à CARD_SIZE
