"""Tests de layout (plan polish Task 3 / finding F3) : les paires label+contrôle
des barres de filtres sont INDIVISIBLES au wrap — un FlowLayout wrappe la paire
entière, jamais le label séparé de son contrôle (« Tri : » orphelin) — et le
compteur de résultats est ancré à droite de la barre.
"""

import os
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from pitare.daemon.client import MediaPage, TorrentResult


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def _direct_children(widget, cls=QWidget):
    # children() (pas findChildren(cls, "") : en PySide6, name "" ne matche que les
    # widgets SANS objectName — un #segControl nommé serait exclu à tort)
    return [c for c in widget.children() if isinstance(c, cls)]


def _pair_label_and_control(box):
    """(QLabel#filterLabel, contrôle) d'une paire #filterPair (enfants directs)."""
    lab = box.findChild(QLabel, "filterLabel")
    assert lab is not None, "la paire doit contenir un QLabel#filterLabel"
    others = [w for w in _direct_children(box) if w is not lab]
    assert len(others) == 1, "la paire doit contenir exactement un contrôle"
    return lab, others[0]


def _assert_pairs_indivisible(widget, min_pairs, what):
    """Chaque paire #filterPair de `widget` : label et contrôle sur la même ligne."""
    pairs = widget.findChildren(QWidget, "filterPair")
    assert len(pairs) >= min_pairs, f"{what}: {len(pairs)} paires trouvées, >= {min_pairs} attendues"
    for box in pairs:
        lab, ctrl = _pair_label_and_control(box)
        lay = box.layout()
        box.resize(box.sizeHint())  # géométrie déterministe même si la paire est cachée
        lay.activate()
        assert lab.y() == ctrl.y(), f"{what}: paire rompue au wrap ({lab.text()!r} séparé de son contrôle)"
        assert lab.x() + lab.width() <= ctrl.x(), f"{what}: label après le contrôle ({lab.text()!r})"
    return pairs


# --- helper filter_pair -------------------------------------------------------


def test_filter_pair_is_one_indivisible_block(app):
    from PySide6.QtWidgets import QComboBox

    from pitare.ui.filter_chips import filter_pair

    combo = QComboBox()
    combo.addItem("Tous")
    box = filter_pair("Genre :", combo)
    assert box.objectName() == "filterPair"
    lab, ctrl = _pair_label_and_control(box)
    assert lab.text() == "Genre :"
    assert ctrl is combo  # le contrôle est embarqué dans la paire (reparenté)
    box.resize(box.sizeHint())
    box.layout().activate()
    assert lab.y() == ctrl.y()  # même ligne dans la paire
    assert lab.x() + lab.width() <= ctrl.x()  # label à gauche du contrôle
    assert box.layout().contentsMargins().left() == 0  # pas de marge parasite


def test_flowlayout_stretch_right_anchors_following_items(app):
    """FlowLayout : un stretch suivi d'items les ancre à droite de la ligne courante
    quand ils tiennent (le stretch n'absorbe que le slack, pas toute la ligne)."""
    from PySide6.QtWidgets import QLabel

    from pitare.ui.flow_layout import FlowLayout

    host = QWidget()
    host.resize(400, 100)
    lay = FlowLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    left = QLabel("gauche")
    left.setFixedWidth(100)
    count = QLabel("5 titres")
    count.setFixedWidth(60)
    lay.addWidget(left)
    lay.addStretch(1)
    lay.addWidget(count)
    host.show()
    QTest.qWait(30)
    assert left.x() == 0
    # le compteur est collé à droite (moins le stretch qui absorbe le slack avant lui)
    assert count.x() + count.width() >= 400 - 2, f"compteur pas ancré à droite: x={count.x()} w={count.width()}"
    assert count.y() == left.y()  # même ligne, pas wrappé


# --- catalogue ---------------------------------------------------------------


RESULTS = [
    TorrentResult(title="Alpha", uri="", media_type="movie", extra={"year": 2020, "rating": 8.5, "genre_ids": [28]}),
    TorrentResult(title="Beta", uri="", media_type="movie", extra={"year": 1999, "rating": 5.0, "genre_ids": [35]}),
    TorrentResult(title="Gamma", uri="", media_type="show", extra={"first_air_date": "2010-05-01", "vote_average": 7.2}),
]


class FakeClient:
    base_url = "http://127.0.0.1:65220"

    DEFAULT_GENRES = [{"id": 28, "name": "Action"}, {"id": 18, "name": "Drame"}]

    def genres(self, kind):
        return list(self.DEFAULT_GENRES)

    def list_page(self, kind, list_name, genre=None, year=None, page=1, limit=None):
        return MediaPage(items=list(RESULTS), page=page, limit=limit or 100, total_pages=1, total_results=len(RESULTS))

    def trakt_page(self, kind, chart, page=1, limit=None):
        return self.list_page(kind, chart, page=page, limit=limit)

    def discover_page(self, kind, params, page=1, limit=100):
        return self.list_page(kind, "discover", page=page, limit=limit)


def _wait_workers(w, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        pending = [wk for wk in (w._worker, getattr(w, "_genre_worker", None),
                                  getattr(w, "_caps_worker", None))
                   if wk is not None and wk.isRunning()]
        if not pending:
            break
        for wk in pending:
            wk.wait(100)
        QTest.qWait(20)
    QTest.qWait(50)


@pytest.fixture
def catalogue(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    from pitare.ui.catalogue import CatalogueWidget

    w = CatalogueWidget(FakeClient())
    w.ensure_loaded()
    w.show()
    _wait_workers(w)
    yield w
    w.stop()
    w.close()
    w.deleteLater()


def test_catalogue_filter_pairs_stay_on_one_line_at_narrow_width(app, catalogue):
    """Dans le volet latéral ouvert, chaque paire label+contrôle wrappe comme UN bloc :
    label et combo ont le même y (jamais « Tri : » orphelin)."""
    catalogue.filters_btn.setChecked(True)  # ouvre le volet des filtres
    catalogue.resize(700, 600)
    QTest.qWait(50)
    # genre/année/note/vu/bibliothèque/tri = 6 paires indivisibles dans le volet
    _assert_pairs_indivisible(catalogue.drawer, 6, "volet catalogue")


def test_catalogue_count_label_anchored_right_at_narrow_width(app, catalogue):
    """À largeur étroite, le compteur « n titres » reste ancré à droite de la barre :
    accolé au bouton Filtres (après le stretch, jamais orphelin à gauche), et le pager
    compact (2026-12-13) occupe l'extrême droite, entièrement visible."""
    catalogue.resize(700, 600)
    QTest.qWait(50)
    lbl = catalogue.count_label
    assert lbl.width() > 0
    gap = catalogue.filters_btn.x() - (lbl.x() + lbl.width())
    assert 0 <= gap <= 8, f"compteur pas accolé à droite du stretch: gap={gap}"
    assert catalogue.prev_btn.isVisibleTo(catalogue) and catalogue.next_btn.isVisibleTo(catalogue)
    assert catalogue.next_btn.x() + catalogue.next_btn.width() <= catalogue.width()


def test_catalogue_advanced_panel_pairs_indivisible(app, catalogue):
    """Panneau « Découverte avancée » : paires propres, « Depuis » et « Jusqu'en »
    dans UNE paire (jamais wrapés bizarrement l'un sans l'autre)."""
    catalogue.filters_btn.setChecked(True)  # volet ouvert : le panneau avancé est dedans
    catalogue.adv_btn.setChecked(True)
    catalogue.resize(700, 600)
    QTest.qWait(50)
    panel = catalogue.advanced_panel
    pairs = _assert_pairs_indivisible(panel, 5, "panneau avancé catalogue")
    # la paire « années » embarque les DEUX spinbox (Depuis + Jusqu'en)
    years_pairs = [b for b in pairs
                   if b.findChild(QLabel, "filterLabel") is not None
                   and "année" in b.findChild(QLabel, "filterLabel").text().lower()]
    assert years_pairs, "paire « années » introuvable dans le panneau avancé"
    from PySide6.QtWidgets import QSpinBox

    spins = years_pairs[0].findChildren(QSpinBox)
    assert len(spins) == 2, "Depuis + Jusqu'en doivent être dans la même paire"


# --- anime -------------------------------------------------------------------


class FakeAnimeClient:
    """Client daemon factice « récent » (caps discover patch 0004+0005+0006)."""

    def search(self, q, t):
        return []

    def discover_params(self):
        return {"movies": ["with_genres"],
                "shows": ["with_genres", "with_keywords", "air_date.gte", "anime_pool"],
                "sort_by": {"movies": ["popularity.desc"],
                            "shows": ["popularity.desc", "last_air_date.desc"]}}

    def genres(self, kind):
        return [{"id": 28, "name": "Action"}, {"id": 18, "name": "Drama"},
                {"id": 35, "name": "Comédie"}]

    def discover_page(self, kind, params, page=1, limit=100):
        from pitare.daemon.client import MediaPage, TorrentResult

        items = [TorrentResult(title=f"Anime {i}", uri="", media_type="show",
                               extra={"tmdb_id": i, "year": 2024}) for i in range(1, 6)]
        return MediaPage(items=items, page=page, limit=limit, total_pages=1, total_results=5)


@pytest.fixture
def anime_tab(app, tmp_path, monkeypatch):
    import pitare.ui.anime_tab as at

    monkeypatch.setattr("pitare.ui.anime_tab.default_config_dir", lambda: tmp_path)
    w = at.AnimeTab(FakeAnimeClient(), cache_dir=tmp_path)
    _wait_workers(w)
    w.show()
    yield w
    w.stop()
    w.loader.stop()
    w.close()
    w.deleteLater()


def test_anime_drawer_pairs_stay_on_one_line_at_narrow_width(app, anime_tab):
    """Dans le volet anime ouvert, les paires année/note/tri sont des
    blocs indivisibles (label et combo sur la même ligne)."""
    anime_tab.filters_btn.setChecked(True)  # ouvre le volet des filtres
    anime_tab.resize(700, 600)
    QTest.qWait(50)
    _assert_pairs_indivisible(anime_tab.drawer, 3, "volet anime")


def test_anime_advanced_panel_pairs_and_genre_picker_chips(app, anime_tab):
    """Panneau avancé anime : paires pays/langue indivisibles, et le sélecteur de
    genres est un GenrePicker en chips (FlowLayout wrap, segmented Inclure/Exclure)."""
    from PySide6.QtWidgets import QPushButton

    anime_tab.filters_btn.setChecked(True)  # volet ouvert : le panneau avancé est dedans
    anime_tab.advanced_btn.setChecked(True)
    anime_tab.resize(700, 600)
    QTest.qWait(50)
    chips = anime_tab.genre_picker.findChildren(QPushButton, "chipSoft")
    assert len(chips) == 3  # Action, Drama, Comédie (genres TMDB du client factice)
    seg = anime_tab.genre_picker.findChildren(QPushButton, "segBtn")
    assert len(seg) == 2    # Inclure / Exclure
    _assert_pairs_indivisible(anime_tab.advanced_panel, 2, "panneau avancé anime")


# --- recherche (sections média + torrents) ------------------------------------


class FakeSearchClient:
    base_url = "http://127.0.0.1:65220"

    def search(self, query, media_type=None):
        return []

    def search_torrents(self, query, progress_cb=None, streams_cb=None):
        return []


@pytest.fixture
def search_tab(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    from pitare.ui.search_tab import SearchTab

    tab = SearchTab(FakeSearchClient())
    tab.show()
    deadline = time.monotonic() + 5.0
    while tab._workers and time.monotonic() < deadline:
        for w in list(tab._workers.values()):
            if w.isRunning():
                w.wait(100)
        QTest.qWait(20)
    QTest.qWait(50)
    yield tab
    tab.stop()
    tab.close()
    tab.deleteLater()


def test_search_tab_filter_pairs_indivisible(app, search_tab):
    """Sections média (type/note/année/genre) et torrents (qualité/seeders/source/
    taille/exclusions) : chaque label+contrôle est une paire indivisible au wrap."""
    search_tab.resize(700, 600)
    QTest.qWait(50)
    # media: type/note/année/genre (4) + raw: qualité/seeders/source (3) + taille/exclusions (2) = 9
    _assert_pairs_indivisible(search_tab, 9, "recherche")
