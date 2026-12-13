"""Hero banner : sans backdrop ni poster -> placeholder degrade + initiales (F4),
comme les cartes (placeholder_pixmap)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QProgressBar, QWidget  # noqa: E402

from pitare.ui.hero_banner import HeroBanner  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _unique_colors(img):
    colors = set()
    for y in range(0, img.height(), 2):
        for x in range(0, img.width(), 2):
            c = img.pixelColor(x, y)
            colors.add((c.red(), c.green(), c.blue(), c.alpha()))
    return colors


def _corners(img):
    return [
        img.pixelColor(0, 0),
        img.pixelColor(img.width() - 1, 0),
        img.pixelColor(0, img.height() - 1),
        img.pixelColor(img.width() - 1, img.height() - 1),
    ]


def test_hero_poster_placeholder_when_no_poster(app):
    """F4 : set_backdrop(None) avec un titre -> la zone poster du hero a un pixmap
    non vide, degrade (>= 2 couleurs, coins distincts)."""
    hero = HeroBanner()
    hero.resize(800, 340)
    hero.title_label.setText("Big Buck")
    hero.set_backdrop(None)
    pix = hero.poster.pixmap()
    assert pix is not None and not pix.isNull()
    img = pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    assert len(_unique_colors(img)) >= 2
    assert len({(c.red(), c.green(), c.blue(), c.alpha()) for c in _corners(img)}) >= 2
    hero.close()
    hero.deleteLater()


def test_hero_backdrop_placeholder_when_no_backdrop(app):
    """F4 : sans backdrop, le hero peint un placeholder degrade (plus de rectangle sombre uni)."""
    hero = HeroBanner()
    hero.resize(800, 340)
    hero.title_label.setText("Big Buck")
    hero.set_backdrop(None)
    fallback = getattr(hero, "_fallback", None)
    assert fallback is not None and not fallback.isNull()
    img = fallback.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    assert len(_unique_colors(img)) >= 2
    hero.close()
    hero.deleteLater()


def test_hero_real_backdrop_and_poster_win_over_placeholder(app):
    """Un vrai backdrop/poster remplace le placeholder (pas de regression)."""
    hero = HeroBanner()
    hero.resize(800, 340)
    hero.title_label.setText("Big Buck")
    hero.set_backdrop(None)
    real = QPixmap(64, 64)
    real.fill(QColor(200, 30, 30))
    hero.set_backdrop(real)
    assert hero._backdrop is not None and not hero._backdrop.isNull()
    hero.set_poster(real)
    pix = hero.poster.pixmap()
    assert pix is not None and pix.toImage() == real.toImage()
    hero.close()
    hero.deleteLater()


def test_hero_no_title_no_placeholder_no_crash(app):
    """Sans titre connu, pas de placeholder (rien a afficher) mais pas de crash."""
    hero = HeroBanner()
    hero.resize(800, 340)
    hero.set_backdrop(None)
    hero.set_poster(None)
    pix = hero.poster.pixmap()
    assert pix is None or pix.isNull()
    assert getattr(hero, "_fallback", None) is None
    hero.close()
    hero.deleteLater()


def test_hero_shows_progress_bar_and_percent(app):
    """F6 : le hero « Reprendre » affiche une fine barre de progression + le %,
    au lieu du texte brut « 42% »."""
    h = HeroBanner()
    h.set_progress(0.42)  # nouvelle méthode
    bar = h.findChild(QProgressBar, "heroProgress")
    assert bar is not None and bar.value() == 42
    assert not bar.isTextVisible()
    lbl = h.findChild(QLabel, "heroProgressLabel")
    assert lbl is not None and lbl.text() == "42%"
    assert not h.findChild(QLabel, "heroProgressText")  # plus de texte brut
    h.close()
    h.deleteLater()


def test_hero_progress_row_hidden_when_no_resume(app):
    """F6 : ratio < 0 (pas de reprise) -> la ligne de progression est cachée."""
    h = HeroBanner()
    row = h.findChild(QWidget, "heroProgressRow")
    assert row is not None and not row.isVisibleTo(h)  # cachée par défaut
    h.set_progress(0.42)
    assert row.isVisibleTo(h)
    h.set_progress(-1)
    assert not row.isVisibleTo(h)
    h.close()
    h.deleteLater()


def test_hero_poster_placeholder_rendered_once_per_key(app, monkeypatch):
    """u14 : le placeholder du poster est mis en cache (titre, taille) comme _fallback :
    un repaint ne regénère pas le pixmap (count via monkeypatch sur placeholder_pixmap)."""
    import pitare.ui.hero_banner as hb
    from PySide6.QtTest import QTest

    calls = []
    real = hb.placeholder_pixmap

    def counting(title, size, theme="dark", initials=True):
        calls.append((title, size.width(), size.height()))
        return real(title, size, theme=theme)  # le cache ne dépend pas de `initials`

    monkeypatch.setattr(hb, "placeholder_pixmap", counting)
    hero = HeroBanner()
    hero.resize(800, 340)
    hero.title_label.setText("Big Buck")
    hero.set_backdrop(None)
    hero.show()
    QTest.qWait(30)
    hero.grab()
    n = len(calls)
    assert n >= 1
    hero.grab()
    hero.update()
    QTest.qWait(30)
    hero.grab()
    assert len(calls) == n, f"placeholder régénéré au repaint: {len(calls)} > {n}"
    hero.close()
    hero.deleteLater()


def test_hero_backdrop_placeholder_without_initials_poster_with(app, monkeypatch):
    """N1 : sans backdrop, le placeholder de FOND du hero est demandé avec
    initials=False (dégradé seul, un vrai backdrop n'a pas d'initiales) et celui
    du POSTER avec initials=True (comme les cartes)."""
    import pitare.ui.hero_banner as hb
    from pitare.ui.hero_banner import POSTER_H, POSTER_W

    calls = []

    def spy(title, size, theme="dark", initials=True):
        calls.append(((size.width(), size.height()), initials))
        pix = QPixmap(size)
        pix.fill(QColor(40, 44, 54))
        return pix

    monkeypatch.setattr(hb, "placeholder_pixmap", spy)
    hero = HeroBanner()
    hero.resize(800, 340)
    hero.title_label.setText("Big Buck")
    hero.set_backdrop(None)
    backdrop_calls = [init for (w, h), init in calls if (w, h) == (800, 340)]
    poster_calls = [init for (w, h), init in calls if (w, h) == (POSTER_W, POSTER_H)]
    assert backdrop_calls, "placeholder de backdrop non demandé"
    assert all(init is False for init in backdrop_calls), f"backdrop demandé AVEC initiales: {backdrop_calls}"
    assert poster_calls, "placeholder de poster non demandé"
    assert all(init is True for init in poster_calls), f"poster demandé SANS initiales: {poster_calls}"
    hero.close()
    hero.deleteLater()


def test_hero_lib_badge_hidden_when_text_empty(app):
    """N2 : set_lib_badge('') cache le badge heroLibBadge (plus de carré arrondi
    vide en haut à droite du hero) ; un texte le rend visible."""
    hero = HeroBanner()
    hero.resize(800, 340)
    assert not hero.lib_badge.isVisibleTo(hero)  # vide par défaut -> caché
    hero.set_lib_badge("Dans ma bibliothèque")
    assert hero.lib_badge.isVisibleTo(hero)
    assert hero.lib_badge.text() == "Dans ma bibliothèque"
    hero.set_lib_badge("")
    assert not hero.lib_badge.isVisibleTo(hero)
    hero.close()
    hero.deleteLater()


def test_backdrop_scaling_is_cached_per_size(app):
    """Le backdrop scalé est mis en cache par (source, taille) : paintEvent ne
    re-scale plus l'image à chaque repaint (fondu de navigation, barre indéterminée)."""
    from PySide6.QtCore import QSize

    hero = HeroBanner()
    hero.resize(400, 340)
    pix = QPixmap(1920, 1080)
    pix.fill(QColor(120, 40, 40))
    hero.set_backdrop(pix)
    s1 = hero._scaled_backdrop_for(hero.size())
    s2 = hero._scaled_backdrop_for(hero.size())
    assert s1 is not None and s1 is s2  # même taille -> même objet, pas de rescale
    s3 = hero._scaled_backdrop_for(QSize(500, 340))
    assert s3 is not s1  # taille changée -> rescale
    hero.set_backdrop(None)  # plus de backdrop ni de titre -> plus de fallback
    assert hero._scaled_backdrop_for(hero.size()) is None
    hero.close()
    hero.deleteLater()


def _lin(v):
    """Luminance relative d'un canal 0..255 (sRGB -> linéaire, WCAG)."""
    s = v / 255.0
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def test_hero_white_text_contrast_on_bright_backdrop(app):
    """WCAG AA : sur un backdrop blanc pur (pire cas), le bloc texte du hero
    (meta -> cast) garde un contraste >= 4.5:1 avec le texte blanc.
    La médiane de luminance ignore les pixels du texte blanc lui-même."""
    import statistics

    from PySide6.QtTest import QTest

    hero = HeroBanner()
    hero.resize(1000, 340)
    hero.title_label.setText("Kimetsu no Yaiba")
    hero.meta_label.setText("Série · ★ 8.6")
    hero.overview_label.setText("Un synopsis raisonnablement long pour occuper deux lignes dans le hero.")
    for _name in ("Natsuki Hanae", "Akari Kito", "Hiro Shimono"):
        _chip = QLabel(_name)
        _chip.setObjectName("chip")
        hero.cast_row.addWidget(_chip)
    hero.cast_widget.setVisible(True)
    white = QPixmap(1000, 340)
    white.fill(QColor(255, 255, 255))
    hero.set_backdrop(white)
    hero.show()
    QTest.qWait(100)  # laisse paintEvent passer
    img = hero.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    top = hero.meta_label.y()
    bottom = hero.cast_widget.y() + hero.cast_widget.height()
    assert bottom > top
    lums = []
    for y in range(top, bottom, 2):
        for x in range(0, img.width(), 4):
            c = img.pixelColor(x, y)
            lums.append(0.2126 * _lin(c.red()) + 0.7152 * _lin(c.green()) + 0.0722 * _lin(c.blue()))
    L = statistics.median(lums)
    contrast = 1.05 / (L + 0.05)  # texte blanc (L=1) sur fond de luminance L
    assert contrast >= 4.5, f"contraste {contrast:.2f}:1 < 4.5:1 sur backdrop blanc"
    hero.close()
    hero.deleteLater()


def test_hero_overview_not_clipped_hero_grows(app):
    """Régression « synopsis crop » : plus de hauteur max à 2 lignes sur le label,
    le hero a une hauteur MINIMALE de 340 px et grandit pour afficher tout le texte."""
    from PySide6.QtTest import QTest

    NO_CLAMP = 16777215  # QWIDGETSIZE_MAX (non exporté par ce build PySide6)
    hero = HeroBanner()
    assert hero.minimumHeight() == 340  # HERO_HEIGHT : min, pas fixe
    assert hero.maximumHeight() >= NO_CLAMP
    assert hero.overview_label.maximumHeight() >= NO_CLAMP  # plus de clamp 2 lignes
    long_text = ("L'ascension fulgurante de Matt Hagen, de gamin des rues de Gotham à star hollywoodienne, "
                 "est brutalement interrompue lorsqu'un baron du crime le laisse atrocement défiguré. ") * 6
    hero.overview_label.setText(long_text)
    hero.resize(1000, 340)
    QTest.qWait(30)
    needed = hero.overview_label.heightForWidth(hero.right if hasattr(hero, "right") else hero.width() - 48)
    # tout le synopsis tient dans la hauteur allouée au label (pas de crop)
    assert hero.overview_label.height() >= needed - 2
    # et le hero a grandi au-delà du minimum pour contenir le texte
    hero.adjustSize()
    assert hero.sizeHint().height() > 340 or hero.overview_label.height() <= 2 * hero.overview_label.fontMetrics().lineSpacing()
    hero.close()
    hero.deleteLater()


def test_hero_cast_link_color_in_qss(app):
    """Le casting est en badges (chips) avec liens cliquables : le QSS colore les
    <a> des chips comme le texte du chip (muted), souligné au survol."""
    from pitare.ui.theme import stylesheet
    from pitare.ui.tokens import tokens

    qss = stylesheet("dark")
    assert "QLabel#chip a {" in qss
    assert "QLabel#chip a:hover {" in qss
    block = qss.split("QLabel#chip a {")[1].split("}")[0]
    assert tokens("dark")["muted"] in block
    assert "QLabel#castPrefix {" in qss
    assert "QLabel#heroCast" not in qss  # l'ancien label texte du casting est supprimé
    # badges acteurs : texte blanc (sélecteur d'attribut [cast="true"])
    assert 'QLabel#chip[cast="true"] {' in qss
    block_cast = qss.split('QLabel#chip[cast="true"] {')[1].split("}")[0]
    assert "#ffffff" in block_cast
    assert 'QLabel#chip[cast="true"] a {' in qss


def test_hero_top_row_left_aligned_and_poster_at_title_level(app):
    """Alignements fiche détail : bouton retour + fil d'Ariane à l'extrême gauche
    du hero (rangée pleine largeur), et poster remonté au niveau du titre."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton

    hero = HeroBanner()
    hero.resize(1000, 460)
    back = QPushButton("")
    back.setFixedSize(36, 36)
    hero.top_row.insertWidget(0, back)
    hero.actions_row.addStretch(1)  # comme la page détail (boutons d'action à droite)
    hero.breadcrumb.setText("KIMETSU NO YAIBA › SAISONS")
    hero.title_label.setText("Kimetsu no Yaiba")
    hero.show()
    QTest.qWait(50)
    margin = hero.layout().contentsMargins().left()  # marges du layout principal (24)
    assert back.x() == margin  # bouton retour collé au bord gauche du hero
    assert hero.breadcrumb.x() == margin + back.width() + hero.top_row.spacing()
    assert hero.poster.x() == margin  # le poster est aligné à gauche aussi
    assert abs(hero.poster.y() - hero.title_label.y()) <= 2  # poster au niveau du titre
    hero.close()
    hero.deleteLater()
