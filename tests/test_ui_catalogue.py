"""Tests offscreen des filtres du catalogue (genre, annee, note min., tri note)."""

import os
import time

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import DaemonError, MediaPage, TorrentResult
from pitare.ui.catalogue import CatalogueWidget


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


RESULTS = [
    TorrentResult(title="Alpha", uri="", media_type="movie", extra={"year": 2020, "rating": 8.5, "genre_ids": [28]}),
    TorrentResult(title="Beta", uri="", media_type="movie", extra={"year": 1999, "rating": 5.0, "genre_ids": [35]}),
    TorrentResult(title="Gamma", uri="", media_type="show", extra={"first_air_date": "2010-05-01", "vote_average": 7.2, "genres": [{"id": 18, "name": "Drame"}]}),
]


class FakeClient:
    base_url = "http://127.0.0.1:65220"

    DEFAULT_GENRES = [{"id": 28, "name": "Action"}, {"id": 12, "name": "Aventure"},
                      {"id": 18, "name": "Drame"}, {"id": 35, "name": "Comédie"}]

    def __init__(self, pages=None, genres=None, total_pages=None, discover_supported=True):
        self.calls = 0
        self.log = []
        self.pages = pages or {}  # (kind, list_name, page) -> list[TorrentResult]
        self.total_pages = total_pages  # force, sinon deduit des cles de self.pages
        self.genres_map = genres or {}  # kind -> [{"id": int, "name": str}]
        self.discover_supported = discover_supported  # False = daemon non patché (404 sur /discover)

    def genres(self, kind):
        """Genres localises par kind, comme GET /api/{kind}/genres (defaut : inclut l'id 28)."""
        return list(self.genres_map.get(kind, self.DEFAULT_GENRES))

    def list_page(self, kind, list_name, genre=None, year=None, page=1, limit=None):
        """Comme client.list_page : renvoie un MediaPage avec la meta de pagination."""
        self.calls += 1
        self.log.append(("list", kind, list_name, genre, year, page, limit))
        if self.pages:
            items = list(self.pages.get((kind, list_name, page), []))
            tp = self.total_pages or max((p for (k, ln, p) in self.pages
                                          if k == kind and ln == list_name), default=1)
        else:
            items = list(RESULTS)
            tp = self.total_pages or 1
        return MediaPage(items=items, page=page, limit=limit or 100,
                         total_pages=tp, total_results=len(items))

    def list(self, kind, list_name, genre=None, year=None, page=1, limit=None):
        return self.list_page(kind, list_name, genre=genre, year=year, page=page, limit=limit).items

    def trakt_page(self, kind, chart, page=1, limit=None):
        self.calls += 1
        self.log.append(("trakt", kind, chart, page))
        return MediaPage(items=list(RESULTS), page=page, limit=limit or 100,
                         total_pages=1, total_results=len(RESULTS))

    def trakt(self, kind, chart, page=1):
        return self.trakt_page(kind, chart, page=page).items

    def discover_page(self, kind, params, page=1, limit=100):
        """Comme client.discover_page : GET /api/{kind}/discover (patch daemon 0003).
        discover_supported=False simule un daemon non patché -> DaemonError(status=404)."""
        self.calls += 1
        self.log.append(("discover", kind, dict(params), page, limit))
        if not self.discover_supported:
            api_kind = "shows" if kind in ("show", "shows", "tv", "serie") else "movies"
            raise DaemonError(f"erreur daemon (404) sur /api/{api_kind}/discover: not found", status=404)
        items = list(RESULTS)
        return MediaPage(items=items, page=page, limit=limit or 100,
                         total_pages=1, total_results=len(items))


def _wait_loaded(w, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        pending = [wk for wk in (w._worker, getattr(w, "_genre_worker", None))
                   if wk is not None and wk.isRunning()]
        if not pending:
            break
        for wk in pending:
            wk.wait(100)
        QTest.qWait(20)
    QTest.qWait(50)


def _wait_genres(w, timeout=5.0):
    """Attend la fin du worker des genres (peuplement de la combo genre)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        wk = getattr(w, "_genre_worker", None)
        if wk is None or not wk.isRunning():
            break
        wk.wait(100)
        QTest.qWait(20)
    QTest.qWait(50)


@pytest.fixture
def catalogue(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    w = CatalogueWidget(FakeClient())
    w.ensure_loaded()  # chargement lazy à l'ouverture de l'onglet
    w.show()
    _wait_loaded(w)
    _wait_genres(w)  # combo genre peuplee depuis client.genres(kind)
    yield w
    w.close()
    w.deleteLater()


def _titles(w):
    return [r.title for r in w._filtered()]


def test_no_filter_returns_all(app, catalogue):
    assert sorted(_titles(catalogue)) == ["Alpha", "Beta", "Gamma"]


def test_open_debounce_is_per_card(app, catalogue):
    """Deux cartes DIFFÉRENTES activées à < 500 ms doivent toutes deux s'ouvrir
    (la clé de debounce inclut l'identité de l'item, pas une clé 'grid' constante)."""
    opened = []
    catalogue.open_media.connect(opened.append)
    catalogue.grid.setCurrentRow(0)
    catalogue._on_open()
    catalogue.grid.setCurrentRow(1)
    catalogue._on_open()  # carte suivante, < 500 ms après : PAS un doublon
    assert len(opened) == 2
    catalogue.grid.setCurrentRow(1)
    catalogue._on_open()  # même carte à < 500 ms : doublon, ignoré
    assert len(opened) == 2


def test_lazy_loading_no_request_until_tab_opened(app, tmp_path, monkeypatch):
    """Aucun chargement à la création du widget : la requête part à l'ouverture
    de l'onglet (ensure_loaded), une seule fois."""
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    client = FakeClient()
    w = CatalogueWidget(client)
    assert w._worker is None and not w._loaded and client.calls == 0  # rien au démarrage
    w.ensure_loaded()
    _wait_loaded(w)
    QTest.qWait(50)
    assert w._loaded and client.calls == 1 and len(w.all_results) == 3
    w.ensure_loaded()  # onglet rouvert : déjà chargé, pas de nouvelle requête
    QTest.qWait(50)
    assert client.calls == 1
    w.stop()
    w.close()
    w.deleteLater()


def test_by_genre_list_entry_filters_server_side(app, catalogue):
    """L'entrée explicite « Par genre » de la combo liste reste un filtrage SERVEUR
    (by_genre + param genre) : c'est la seule qui envoie genre/année au daemon."""
    from pitare.ui.catalogue import LISTS_BY_KIND
    idx = next(i for i, (_, n) in enumerate(LISTS_BY_KIND["movies"]) if n == "by_genre")
    catalogue.list_filter.setCurrentIndex(idx)
    _wait_loaded(catalogue)
    gidx = next(i for i in range(catalogue.genre_filter.count())
                if catalogue.genre_filter.itemData(i) == 28)
    catalogue.genre_filter.setCurrentIndex(gidx)
    _wait_loaded(catalogue)
    last = catalogue.client.log[-1]
    assert last[0] == "list" and last[2] == "by_genre" and last[3] == 28 and last[5] == 1


def test_year_filter_is_spinbox_1870_2100_with_all_special(app, catalogue):
    from PySide6.QtWidgets import QSpinBox
    assert isinstance(catalogue.year_filter, QSpinBox)
    assert catalogue.year_filter.minimum() == 1870 and catalogue.year_filter.maximum() == 2100
    assert catalogue.year_filter.specialValueText() != ""   # "Toutes" quand value == minimum


def test_genres_come_from_api_per_kind(app, tmp_path, monkeypatch):
    """Les genres de la combo viennent de client.genres(kind) (API localisee par kind) :
    un widget 'shows' a les genres series, pas l'id 28 (genre film)."""
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    client = FakeClient(genres={"shows": [{"id": 10759, "name": "Action & Aventure"}]})
    w = CatalogueWidget(client, kind="shows")
    w._on_genres(client.genres("shows"))  # simule le retour du worker genres
    ids = [w.genre_filter.itemData(i) for i in range(w.genre_filter.count())]
    assert ids[0] is None                      # "Tous" reste en index 0
    assert 10759 in ids and 28 not in ids      # genre serie, pas un genre film
    assert w._genre_cache.get("shows") == [{"id": 10759, "name": "Action & Aventure"}]
    w.stop(); w.close(); w.deleteLater()


def test_genre_cache_is_per_instance_not_shared(app, tmp_path, monkeypatch):
    """u14 : le cache de genres est porté par l'instance (isolation entre widgets/tests :
    test_ui_filter_layout puis test_ui_catalogue dans le même processus doivent passer)."""
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    c1 = FakeClient(genres={"movies": [{"id": 28, "name": "Action"}]})
    c2 = FakeClient(genres={"movies": [{"id": 18, "name": "Drame"}]})
    w1 = CatalogueWidget(c1, kind="movies")
    w2 = CatalogueWidget(c2, kind="movies")
    assert w1._genre_cache is not w2._genre_cache
    w1._on_genres(c1.genres("movies"))
    assert w1._genre_cache.get("movies") == [{"id": 28, "name": "Action"}]
    assert w2._genre_cache.get("movies") is None  # pas de fuite d'une instance à l'autre
    w1.stop(); w1.close(); w1.deleteLater()
    w2.stop(); w2.close(); w2.deleteLater()


def test_by_genre_list_sends_year_server_side(app, catalogue):
    """Avec la liste explicite « by_genre » + un genre, l'année part en param serveur."""
    from pitare.ui.catalogue import LISTS_BY_KIND
    idx = next(i for i, (_, n) in enumerate(LISTS_BY_KIND["movies"]) if n == "by_genre")
    catalogue.list_filter.setCurrentIndex(idx)
    _wait_loaded(catalogue)
    gidx = next(i for i in range(catalogue.genre_filter.count())
                if catalogue.genre_filter.itemData(i) == 28)
    catalogue.genre_filter.setCurrentIndex(gidx)
    _wait_loaded(catalogue)
    catalogue.year_filter.setValue(2010)
    _wait_loaded(catalogue)
    last = catalogue.client.log[-1]
    assert last[0] == "list" and last[2] == "by_genre" and last[3] == 28 and last[4] == 2010


def test_year_spinbox_minimum_means_no_year_filter(app, catalogue):
    catalogue.year_filter.setValue(2020)   # filtre client-side : aucun appel serveur
    _wait_loaded(catalogue)
    assert _titles(catalogue) == ["Alpha"]
    last = catalogue.client.log[-1]
    assert last[2] != "by_genre" and last[4] is None  # la source reste la liste choisie
    catalogue.year_filter.setValue(catalogue.year_filter.minimum())  # "Toutes"
    _wait_loaded(catalogue)
    assert sorted(_titles(catalogue)) == ["Alpha", "Beta", "Gamma"]
    last = catalogue.client.log[-1]
    assert last[4] is None and last[2] != "by_genre"


def test_rating_min_filter(app, catalogue):
    idx = next(i for i in range(catalogue.rating_filter.count())
               if catalogue.rating_filter.itemData(i) == 8.0)
    catalogue.rating_filter.setCurrentIndex(idx)
    assert _titles(catalogue) == ["Alpha"]


def test_sort_by_rating(app, catalogue):
    idx = next(i for i in range(catalogue.sort_order.count())
               if catalogue.sort_order.itemText(i).lower() in ("note", "rating"))
    catalogue.sort_order.setCurrentIndex(idx)
    assert _titles(catalogue)[0] == "Alpha"


def test_catalogue_clears_grid_while_loading(app, catalogue):
    """m17 : pendant un rechargement, l'ancienne grille est videe (pas de
    contenu stale pendant le chargement)."""
    catalogue.all_results = catalogue.all_results or []
    from pitare.daemon.client import TorrentResult
    catalogue.all_results = [TorrentResult(title=f"T{i}", uri="", media_type="movie") for i in range(5)]
    catalogue._render_page()
    assert catalogue.grid.count() == 5
    catalogue.reload()  # changement de liste : la grille doit etre videe des le depart
    assert catalogue.grid.count() == 0
    assert catalogue.count_label.text() != ""
    catalogue.stop()


def test_count_label_visible_at_narrow_width(app, catalogue):
    """A12 : à largeur étroite, le compteur de résultats reste entièrement visible."""
    catalogue.resize(900, 600)
    catalogue.show()
    from PySide6.QtTest import QTest
    QTest.qWait(30)
    lbl = catalogue.count_label
    assert lbl.width() > 0
    assert lbl.x() + lbl.width() <= catalogue.width(), f"compteur rogné: x={lbl.x()} w={lbl.width()} parent={catalogue.width()}"
    catalogue.close()


def test_default_list_is_recent_releases(app, catalogue):
    """La liste par defaut de chaque onglet est la 1re entree du combobox :
    sorties recentes (now_playing films / on_the_air series)."""
    from pitare.i18n import tr
    from pitare.ui.catalogue import LISTS_BY_KIND
    assert LISTS_BY_KIND["movies"][0][1] == "now_playing"
    assert LISTS_BY_KIND["shows"][0][1] == "on_the_air"
    assert catalogue.list_filter.currentIndex() == 0
    assert catalogue.list_filter.currentText() == tr("catalog.list.movies.now_playing")


def test_skeleton_grid_matches_card_grid(app, tmp_path, monkeypatch):
    """Les skeletons épousent la grille réelle : mêmes colonnes et cartes à
    grid.card_size() une fois la grille chargée (grid_metrics partagé)."""
    from pitare.ui.skeleton import ShimmerCard
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    w = CatalogueWidget(FakeClient())
    w.ensure_loaded()
    assert w.skeletons.isVisibleTo(w)
    cards = w.skeletons.findChildren(ShimmerCard)
    assert cards, "skeletons présents pendant le chargement"
    _wait_loaded(w)
    assert not w.skeletons.isVisibleTo(w)
    w.show()
    QTest.qWait(80)
    w.skeletons.setVisible(True)  # refill au show sur la largeur réelle de la grille
    QTest.qWait(30)
    from pitare.ui.card_grid import grid_metrics

    exp_cols, exp_card_w = grid_metrics(w.grid.available_width())
    cards = w.skeletons.findChildren(ShimmerCard)
    assert cards
    assert w.skeletons._cols == exp_cols
    assert all(c.size() == QSize(exp_card_w, round(exp_card_w * 267 / 200)) for c in cards)
    w.stop(); w.close(); w.deleteLater()


def test_skeleton_grid_uses_same_column_count_as_card_grid(app, tmp_path, monkeypatch):
    """Q2/B2 : les skeletons suivent le même calcul de colonnes que la CardGrid
    réelle à chaque largeur (fonction partagée grid_metrics), pas un calcul dérivé."""
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    w = CatalogueWidget(FakeClient())
    w.ensure_loaded()
    w.show()
    _wait_loaded(w)
    from pitare.ui.card_grid import grid_metrics
    from pitare.ui.skeleton import ShimmerCard

    for width in (900, 1280, 1600, 1920):
        w.resize(width, 800)
        QTest.qWait(60)
        w.skeletons.setVisible(True)   # refill au show
        QTest.qWait(30)
        exp_cols, exp_card_w = grid_metrics(w.grid.available_width())
        assert w.skeletons._cols == exp_cols == w.grid._columns, (
            f"width={width}: skeletons {w.skeletons._cols} cols, attendu {exp_cols}")
        cards = w.skeletons.findChildren(ShimmerCard)
        assert cards and all(c.width() == exp_card_w for c in cards), f"width={width}"
        w.skeletons.setVisible(False)
    w.stop(); w.close(); w.deleteLater()


def test_shimmer_animations_stop_when_skeleton_hidden(app, tmp_path, monkeypatch):
    """P1 : les boucles shimmer ne tournent que tant que la grille de skeletons
    est visible (démarrage au show, arrêt au hide — plus d'animations infinies)."""
    from PySide6.QtCore import QPropertyAnimation

    from pitare.ui import motion
    from pitare.ui.skeleton import ShimmerCard

    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    monkeypatch.setattr(motion, "animations_enabled", lambda: True)  # force les anims (offscreen les coupe)

    import threading

    gate = threading.Event()

    class GatedClient(FakeClient):
        def list_page(self, *a, **k):
            gate.wait(5)
            return super().list_page(*a, **k)

    w = CatalogueWidget(GatedClient())
    w.ensure_loaded()
    w.show()
    QTest.qWait(60)
    cards = w.skeletons.findChildren(ShimmerCard)
    assert cards, "skeletons présents pendant le chargement"
    assert w.skeletons.isVisibleTo(w)
    assert all(c._anim is not None and c._anim.state() == QPropertyAnimation.State.Running for c in cards)
    w.skeletons.hide()
    QTest.qWait(20)
    assert all(c._anim is None or c._anim.state() != QPropertyAnimation.State.Running for c in cards)
    gate.set()
    _wait_loaded(w)
    w.stop(); w.close(); w.deleteLater()


def test_skeletons_shown_while_loading(app, tmp_path, monkeypatch):
    """Pendant le 1er chargement, les skeletons s'affichent au-dessus de la grille ;
    a reception de la page, ils disparaissent."""
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    client = FakeClient()
    w = CatalogueWidget(client)
    w.ensure_loaded()
    assert w.skeletons.isVisibleTo(w)  # chargement en cours -> skeletons
    _wait_loaded(w)
    assert not w.skeletons.isVisibleTo(w)
    w.stop(); w.close(); w.deleteLater()


def test_list_combo_has_trending_and_trakt(app, catalogue):
    from pitare.ui.catalogue import LISTS_BY_KIND
    names = [n for _, n in LISTS_BY_KIND["movies"]]
    assert "trending" in names and "trakt:trending" in names and "trakt:anticipated" in names
    names_s = [n for _, n in LISTS_BY_KIND["shows"]]
    assert "trending" in names_s and "trakt:trending" in names_s and "trakt:watched" in names_s
    assert catalogue.list_filter.count() == len(LISTS_BY_KIND["movies"])


def test_trakt_entry_calls_client_trakt(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    client = FakeClient()
    w = CatalogueWidget(client)
    w.ensure_loaded()
    _wait_loaded(w)
    from pitare.ui.catalogue import LISTS_BY_KIND
    idx = next(i for i, (_, n) in enumerate(LISTS_BY_KIND["movies"]) if n == "trakt:trending")
    w.list_filter.setCurrentIndex(idx)
    _wait_loaded(w)
    assert ("trakt", "movies", "trending", 1) in client.log
    w.stop(); w.close(); w.deleteLater()


def test_next_page_fetches_next_server_page(app, tmp_path, monkeypatch):
    """Pagination serveur : quand la dernière page client est atteinte et que le
    serveur a encore des résultats, next charge la page serveur suivante."""
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    page1 = [TorrentResult(title=f"M{i}", uri="", media_type="movie") for i in range(100)]
    page2 = [TorrentResult(title=f"N{i}", uri="", media_type="movie") for i in range(50)]
    client = FakeClient(pages={("movies", "now_playing", 1): page1,
                              ("movies", "now_playing", 2): page2})
    w = CatalogueWidget(client)
    w.ensure_loaded()
    _wait_loaded(w)
    assert len(w.all_results) == 100 and not w.server_exhausted
    from pitare.ui.catalogue import PAGE_SIZE
    last = (100 + PAGE_SIZE - 1) // PAGE_SIZE - 1
    w.page = last
    w._next_page()  # déclenche le fetch de la page serveur 2
    _wait_loaded(w)
    assert len(w.all_results) == 150 and w.server_exhausted
    assert client.log[-1][5] == 2
    assert w.page == last + 1  # un seul clic sur › affiche la page fetchée (constat #17)
    titles = [w.grid.item(i).data(Qt.ItemDataRole.UserRole).title for i in range(w.grid.count())]
    assert any(t.startswith("N") for t in titles), "la page affichée contient les nouveaux résultats"
    w.stop(); w.close(); w.deleteLater()


def test_catalogue_has_no_quality_filter_and_keeps_all_items(app, catalogue):
    # C1: le filtre qualite n'a plus de sens sur des medias TMDB (quality jamais renseigne)
    assert not hasattr(catalogue, "quality_filter")
    assert sorted(_titles(catalogue)) == ["Alpha", "Beta", "Gamma"]

def test_reload_during_running_worker_restarts_with_latest_state(app, tmp_path, monkeypatch):
    """C6 : un filtre change pendant un chargement en cours ne doit pas etre
    ignore silencieusement : l'ancien worker est annule (graveyard) et un
    NOUVEAU worker est relance avec l'etat courant des filtres."""
    import threading

    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    gate = threading.Event()

    class BlockingClient(FakeClient):
        def list_page(self, *a, **k):
            gate.wait(5)  # bloque tant que le test ne l'a pas libéré
            return super().list_page(*a, **k)

    client = BlockingClient()
    w = CatalogueWidget(client)
    w.ensure_loaded()  # worker 1 démarre et bloque dans list()
    QTest.qWait(100)
    _wait_genres(w)  # combo genre peuplee (worker genres, non bloqué)
    first = w._worker
    assert first is not None and first.isRunning()
    from pitare.ui.catalogue import LISTS_BY_KIND
    idx = next(i for i, (_, n) in enumerate(LISTS_BY_KIND["movies"]) if n == "trending")
    w.list_filter.setCurrentIndex(idx)  # "trending" : déclenche reload() pendant que worker 1 tourne
    QTest.qWait(100)
    assert w._worker is not None and w._worker is not first  # un NOUVEAU worker a été lancé
    assert first in w._graveyard or first.cancelled  # l'ancien a été annulé proprement
    gate.set()
    _wait_loaded(w)
    # le worker annulé (bloqué dans la gate) peut écrire son entrée 'popular' APRÈS
    # le nouveau worker : on vérifie la PRÉSENCE de l'appel 'trending', pas la queue du log
    # (depuis que cancel_worker n'attend plus, l'ancien worker termine en arrière-plan)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not any(e[0] == "list" and e[2] == "trending" for e in w.client.log):
        QTest.qWait(50)
    assert any(e[0] == "list" and e[2] == "trending" for e in w.client.log)  # le nouveau worker a rechargé la liste choisie
    w.stop(); w.close(); w.deleteLater()


def _combo_index(combo, data):
    return next(i for i in range(combo.count()) if combo.itemData(i) == data)


def test_source_stable_when_genre_selected(app, catalogue):  # C2
    """Bug C2 : choisir un genre ne doit PAS changer la source (plus de bascule
    silencieuse sur by_genre) — la liste choisie reste la source du chargement."""
    from pitare.ui.catalogue import LISTS_BY_KIND
    idx = next(i for i, (_, n) in enumerate(LISTS_BY_KIND["movies"]) if n == "trending")
    catalogue.list_filter.setCurrentIndex(idx)
    _wait_loaded(catalogue)
    gidx = next(i for i in range(catalogue.genre_filter.count())
                if catalogue.genre_filter.itemData(i) == 28)
    catalogue.genre_filter.setCurrentIndex(gidx)
    _wait_loaded(catalogue)
    last = catalogue.client.log[-1]
    assert last[0] == "list" and last[2] == "trending"  # PAS by_genre
    assert _titles(catalogue) == ["Alpha"]  # filtrage client-side


def test_genre_filter_is_client_side(app, catalogue):
    """Le filtre genre s'applique côté client sur les items chargés (genre_ids /
    genres id+nom), sans appel by_genre."""
    idx = next(i for i in range(catalogue.genre_filter.count())
               if catalogue.genre_filter.itemData(i) == 28)
    catalogue.genre_filter.setCurrentIndex(idx)
    _wait_loaded(catalogue)
    assert _titles(catalogue) == ["Alpha"]  # Alpha a genre_ids [28]
    assert all(e[2] != "by_genre" for e in catalogue.client.log if e[0] == "list")


def test_year_filter_is_client_side(app, catalogue):
    """Le filtre année s'applique côté client (_year_of), la source reste la liste."""
    catalogue.year_filter.setValue(2020)
    _wait_loaded(catalogue)
    assert _titles(catalogue) == ["Alpha"]  # year 2020
    last = catalogue.client.log[-1]
    assert last[0] == "list" and last[2] == "now_playing" and last[2] != "by_genre"


RESULTS_WL = [
    TorrentResult(title="Alpha", uri="", media_type="movie",
                  extra={"year": 2020, "rating": 8.5, "genre_ids": [28],
                         "watched": False, "in_library": False}),
    TorrentResult(title="Beta", uri="", media_type="movie",
                  extra={"year": 1999, "rating": 5.0, "genre_ids": [35],
                         "watched": True, "in_library": True}),
    TorrentResult(title="Gamma", uri="", media_type="show",
                  extra={"first_air_date": "2010-05-01", "vote_average": 7.2,
                         "genres": [{"id": 18, "name": "Drame"}],
                         "watched": None, "in_library": None}),
]


def _make_wl_widget(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)

    class WLClient(FakeClient):
        def list_page(self, kind, list_name, genre=None, year=None, page=1, limit=None):
            self.calls += 1
            self.log.append(("list", kind, list_name, genre, year, page, limit))
            return MediaPage(items=list(RESULTS_WL), page=page, limit=limit or 100,
                             total_pages=1, total_results=len(RESULTS_WL))

    w = CatalogueWidget(WLClient())
    w.ensure_loaded()
    w.show()
    _wait_loaded(w)
    _wait_genres(w)
    return w


def test_filtered_applies_rating_watched_library(app, tmp_path, monkeypatch):
    """C7 : filtres note / vu / bibliothèque client-side sur extra (None = jamais filtré)."""
    w = _make_wl_widget(app, tmp_path, monkeypatch)
    try:
        w.rating_filter.setCurrentIndex(_combo_index(w.rating_filter, 8.0))
        assert _titles(w) == ["Alpha"]
        w.rating_filter.setCurrentIndex(0)
        w.watched_filter.setCurrentIndex(_combo_index(w.watched_filter, "unwatched"))
        assert sorted(_titles(w)) == ["Alpha", "Gamma"]  # Beta est vu
        w.watched_filter.setCurrentIndex(_combo_index(w.watched_filter, "watched"))
        assert sorted(_titles(w)) == ["Beta", "Gamma"]    # None (Gamma) gardé
        w.watched_filter.setCurrentIndex(0)
        w.library_filter.setCurrentIndex(_combo_index(w.library_filter, "in"))
        assert sorted(_titles(w)) == ["Beta", "Gamma"]
        w.library_filter.setCurrentIndex(_combo_index(w.library_filter, "out"))
        assert sorted(_titles(w)) == ["Alpha", "Gamma"]
    finally:
        w.stop(); w.close(); w.deleteLater()


def test_on_server_page_uses_total_pages_for_exhaustion(app, tmp_path, monkeypatch):
    """C8 : l'épuisement serveur vient de total_pages (meta exacte), pas d'un
    heuristique len(results) < limit."""
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    page1 = [TorrentResult(title=f"M{i}", uri="", media_type="movie") for i in range(100)]
    client = FakeClient(pages={("movies", "now_playing", 1): page1}, total_pages=5)
    w = CatalogueWidget(client)
    w.ensure_loaded()
    _wait_loaded(w)
    assert w.server_page == 1 and w.server_exhausted is False
    for p in range(2, 6):
        w._on_server_page(MediaPage(items=[], page=p, limit=100,
                                   total_pages=5, total_results=500), False)
        assert w.server_page == p
        assert w.server_exhausted is (p >= 5)
    assert w.server_exhausted is True
    w.stop(); w.close(); w.deleteLater()


def test_render_auto_loads_next_server_page_when_filtered_page_empty(app, tmp_path, monkeypatch):
    """C3 : si la page filtrée courante est vide et que le serveur a encore des
    résultats (total_pages), _render_page auto-charge la page serveur suivante."""
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    pages = {("movies", "now_playing", p): [
        TorrentResult(title=f"p{p}_{i}", uri="", media_type="movie", extra={"rating": 5.0})
        for i in range(100)] for p in range(1, 6)}
    client = FakeClient(pages=pages, total_pages=5)
    w = CatalogueWidget(client)
    w.ensure_loaded()
    _wait_loaded(w)
    assert len(w.all_results) == 100 and w.server_exhausted is False
    w.rating_filter.setCurrentIndex(_combo_index(w.rating_filter, 9.0))  # tout est filtré
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and not w.server_exhausted:
        _wait_loaded(w)
        QTest.qWait(50)
    assert w.server_exhausted is True
    assert _titles(w) == []
    assert [e[5] for e in client.log if e[0] == "list"] == [1, 2, 3, 4, 5]  # auto-load 2..5
    w.stop(); w.close(); w.deleteLater()


def test_count_label_shows_filtered_over_loaded(app, catalogue):
    """Le compteur affiche « n affichés / m chargés » quand un filtre est actif."""
    from pitare.i18n import set_language, tr, tr_plural
    set_language("fr")
    catalogue.rating_filter.setCurrentIndex(_combo_index(catalogue.rating_filter, 8.0))
    assert _titles(catalogue) == ["Alpha"]
    text = catalogue.count_label.text()
    assert text == tr("catalog.count.filtered").format(
        shown=tr_plural("catalog.count.shown", 1), loaded=tr_plural("catalog.count.loaded", 3))
    assert text == "1 affiché sur 3 chargés"
    assert "1" in text and "3" in text


# --- Task 7 : panneau « Découverte avancée » via /api/{kind}/discover (patch 0003) ---


def _make_adv_widget(app, tmp_path, monkeypatch, client):
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    w = CatalogueWidget(client)
    w.ensure_loaded()
    w.show()
    w.filters_btn.setChecked(True)  # volet ouvert : le panneau avancé y vit
    _wait_loaded(w)
    _wait_genres(w)  # panneau avancé peuplé depuis client.genres(kind)
    return w


def test_advanced_panel_uses_discover_when_available(app, tmp_path, monkeypatch):
    """Panneau avancé actif + daemon patché -> /api/{kind}/discover avec les bons params."""
    client = FakeClient(discover_supported=True)
    w = _make_adv_widget(app, tmp_path, monkeypatch, client)
    try:
        w.adv_btn.setChecked(True)
        assert w.advanced_panel.isVisible()
        w._set_checked_genres([28, 12], mode="|")  # mode OU
        w.adv_sort.setCurrentIndex(_combo_index(w.adv_sort, "vote_average.desc"))
        w.adv_rating.setValue(7)
        w._apply_advanced()  # déclenche le rechargement
        _wait_loaded(w)
        last = w.client.log[-1]
        assert last[0] == "discover" and last[1] == "movies"
        params = last[2]
        assert params["with_genres"] == "28|12"
        assert params["sort_by"] == "vote_average.desc"
        assert params["vote_average.gte"] == "7" and params["vote_count.gte"] == "50"
        assert "date.gte" not in params and "date.lte" not in params  # pas de plage d'années
        assert w._discover_available is True
    finally:
        w.stop(); w.close(); w.deleteLater()


def test_advanced_panel_falls_back_on_404(app, tmp_path, monkeypatch):
    """Daemon non patché (discover -> DaemonError 404) : repli sur list_page('by_genre',
    genre=1er genre coché) + filtres client-side, et le 404 est mémorisé (pas de retry)."""
    client = FakeClient(discover_supported=False)
    w = _make_adv_widget(app, tmp_path, monkeypatch, client)
    try:
        w.adv_btn.setChecked(True)
        w._set_checked_genres([28], mode="|")
        w._apply_advanced()
        _wait_loaded(w)
        assert w._discover_available is False
        assert any(c[0] == "list" and c[2] == "by_genre" and c[3] == 28 for c in w.client.log)
        # le 404 est mémorisé : aucun nouvel appel discover au chargement suivant
        n_discover = sum(1 for c in w.client.log if c[0] == "discover")
        assert n_discover >= 1
        w._apply_advanced()
        _wait_loaded(w)
        assert sum(1 for c in w.client.log if c[0] == "discover") == n_discover
        last = w.client.log[-1]
        assert last[0] == "list" and last[2] == "by_genre" and last[3] == 28
    finally:
        w.stop(); w.close(); w.deleteLater()


def test_no_advanced_filter_keeps_current_behavior(app, catalogue):
    """Panneau fermé / tous filtres avancés par défaut -> aucun appel discover,
    la dernière requête reste la list_page de la liste choisie."""
    assert not catalogue.adv_btn.isChecked()
    assert not catalogue.advanced_panel.isVisible()
    assert all(c[0] != "discover" for c in catalogue.client.log)
    last = catalogue.client.log[-1]
    assert last[0] == "list" and last[2] == "now_playing"


def test_advanced_year_range_maps_to_date_params(app, tmp_path, monkeypatch):
    """Plage d'années du panneau -> date.gte / date.lte (années) côté serveur."""
    client = FakeClient(discover_supported=True)
    w = _make_adv_widget(app, tmp_path, monkeypatch, client)
    try:
        w.adv_year_from.setValue(2020)
        w.adv_year_to.setValue(2024)
        w._apply_advanced()
        _wait_loaded(w)
        for wk in list(w._graveyard):  # workers annulés : leur fn append encore au log en arrière-plan
            wk.wait(2000)
        disc = [c for c in w.client.log if c[0] == "discover"]
        assert disc, "aucun appel discover"
        # un appel discover porte bien la plage complète (robuste à l'ordre des append :
        # les workers annulés logguent aussi, mais avec des params partiels)
        assert any(c[2].get("date.gte") == "2020" and c[2].get("date.lte") == "2024" for c in disc)
    finally:
        w.stop(); w.close(); w.deleteLater()


# --- Task 12 : chips des filtres actifs + reset, retry visible on erreur ---


def test_filter_chips_reflect_active_filters_and_reset(app, catalogue):
    """2 filtres actifs -> 2 chips visibles ; clic chip genre -> genre remis à « Tous » ;
    « Tout effacer » -> tous les filtres par défaut et chips cachés."""
    from PySide6.QtWidgets import QPushButton

    from pitare.ui.filter_chips import FilterChips

    assert isinstance(catalogue.chips, FilterChips)
    assert catalogue.chips.isHidden()  # aucun filtre actif au départ
    gidx = next(i for i in range(catalogue.genre_filter.count())
                if catalogue.genre_filter.itemData(i) == 28)
    catalogue.genre_filter.setCurrentIndex(gidx)
    catalogue.rating_filter.setCurrentIndex(_combo_index(catalogue.rating_filter, 8.0))
    chips = catalogue.chips.findChildren(QPushButton, "chipSoft")
    assert len(chips) == 2
    assert not catalogue.chips.isHidden()
    # clic sur le chip « genre » -> genre_filter retour à l'index 0 (« Tous »), 1 chip restant
    genre_chip = next(b for b in chips if b.property("chipKey") == "genre")
    genre_chip.click()
    assert catalogue.genre_filter.currentIndex() == 0
    assert len(catalogue.chips.findChildren(QPushButton, "chipSoft")) == 1
    # « Tout effacer » -> tous les filtres par défaut, widget caché
    clear = catalogue.chips.findChild(QPushButton, "secondary")
    assert clear is not None
    clear.click()
    assert catalogue.genre_filter.currentIndex() == 0
    assert catalogue.rating_filter.currentIndex() == 0
    assert catalogue.chips.isHidden()
    assert catalogue.chips.findChildren(QPushButton, "chipSoft") == []


def test_retry_btn_visible_on_list_failure(app, tmp_path, monkeypatch):
    """Après un échec de chargement de la liste, le bouton « Réessayer » est visible."""
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)

    class FailingClient(FakeClient):
        def list_page(self, *a, **k):
            raise DaemonError("boom", status=500)

    w = CatalogueWidget(FailingClient())
    w.show()
    w.ensure_loaded()
    _wait_loaded(w)
    assert w.retry_btn.isVisibleTo(w)
    w.stop(); w.close(); w.deleteLater()


def _badge_blancs(img, w):
    """Pixels blanc pur (texte de badge) dans le coin haut-droite d'une carte."""
    n = 0
    for x in range(w - 70, w - 6):
        for y in range(8, 32):
            c = img.pixelColor(x, y)
            if c.alpha() == 255 and c.red() > 240 and c.green() > 240 and c.blue() > 240:
                n += 1
    return n


def test_catalogue_card_has_year_badge(app, catalogue):
    """F5 : les cartes du catalogue portent un badge annee en haut a droite (comme la recherche)."""
    from PySide6.QtGui import QImage

    from pitare.ui.thumbnails import CARD_SIZE

    catalogue._render_page()
    item = catalogue.grid.item(0)  # Alpha, extra={"year": 2020, ...}
    assert item is not None
    img = item.icon().pixmap(CARD_SIZE).toImage().convertToFormat(QImage.Format.Format_ARGB32)
    assert _badge_blancs(img, CARD_SIZE.width()) > 5  # badge 2020
    item2 = catalogue.grid.item(2)  # Gamma, extra={"first_air_date": "2010-05-01"}
    img2 = item2.icon().pixmap(CARD_SIZE).toImage().convertToFormat(QImage.Format.Format_ARGB32)
    assert _badge_blancs(img2, CARD_SIZE.width()) > 5  # badge 2010 depuis first_air_date


def test_grid_is_wrapping_grid(app, catalogue):
    """La grille catalogue est une vraie grille row-major, pas un slider horizontal."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QListWidget

    assert catalogue.grid.flow() == QListWidget.Flow.LeftToRight
    assert catalogue.grid.isWrapping() is True
    assert catalogue.grid.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert catalogue.grid.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded


def test_grid_wraps_items_to_next_row(app, tmp_path, monkeypatch):
    """Géométrie : à largeur fixée, la carte après la dernière de la 1re ligne passe
    à la ligne suivante (même x, y plus grand) — impossible en slider horizontal."""
    from pitare.ui.thumbnails import CARD_SIZE

    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    items = [TorrentResult(title=f"Item {i}", uri="", media_type="movie", extra={"year": 2000 + i})
             for i in range(10)]
    client = FakeClient(pages={("movies", "now_playing", 1): items})
    w = CatalogueWidget(client)
    w.ensure_loaded()
    _wait_loaded(w)
    w.resize(1200, 900)
    w.show()
    QTest.qWait(50)
    r0 = w.grid.visualItemRect(w.grid.item(0))
    y0 = r0.y()
    cols = sum(1 for i in range(w.grid.count()) if w.grid.visualItemRect(w.grid.item(i)).y() == y0)
    assert cols >= 2, "fenêtre de test trop étroite pour conclure"
    r1 = w.grid.visualItemRect(w.grid.item(1))
    rc = w.grid.visualItemRect(w.grid.item(cols))
    assert r1.y() == r0.y() and r1.x() > r0.x()       # même ligne, à droite
    assert rc.y() > r0.y() and rc.x() <= r0.x() + 4    # wrap sur la ligne suivante
    w.close()
    w.deleteLater()


def test_filter_drawer_toggle_and_layout(app, catalogue):
    """Volet latéral des filtres : fermé par défaut, ouvert/fermé via le bouton
    « Filtres » ; la barre du haut ne garde que liste + compteur + Filtres + retry,
    tous les filtres (genre/année/note/vu/biblio/tri/avancé + chips) vivent dans le volet."""
    top = catalogue.layout().itemAt(0).layout()  # QHBox : liste, stretch, compteur, Filtres, retry
    assert top is not None
    assert not catalogue.drawer.isVisible()  # volet fermé par défaut
    assert top.indexOf(catalogue.list_filter.parentWidget()) >= 0
    assert top.indexOf(catalogue.count_label) >= 0
    assert top.indexOf(catalogue.filters_btn) >= 0
    assert top.indexOf(catalogue.retry_btn) >= 0
    assert top.indexOf(catalogue.genre_filter.parentWidget()) < 0
    assert top.indexOf(catalogue.sort_order.parentWidget()) < 0
    # les filtres vivent dans le volet latéral
    assert catalogue.drawer.isAncestorOf(catalogue.genre_filter)
    assert catalogue.drawer.isAncestorOf(catalogue.sort_order)
    assert catalogue.drawer.isAncestorOf(catalogue.chips)
    assert catalogue.drawer.isAncestorOf(catalogue.advanced_panel)
    # volet en SURIMPRESSION : pas dans la layout racine, enfant direct du widget
    body = catalogue.layout().itemAt(1).layout()
    assert body.indexOf(catalogue.drawer) < 0
    assert body.count() == 1  # seul le contenu (stack) reste dans le corps
    assert catalogue.drawer.parentWidget() is catalogue
    # régression : un QGraphicsEffect (ombre) sur un enfant positionné manuellement
    # (hors layout) empeche le widget d'etre peint sur la plateforme reelle
    assert catalogue.drawer.graphicsEffect() is None
    # la grille ne bouge pas à l'ouverture du volet
    catalogue.resize(1000, 700)
    QTest.qWait(50)
    w_before = catalogue.stack.width()
    catalogue.filters_btn.setChecked(True)
    QTest.qWait(50)
    assert catalogue.drawer.isVisible()
    assert catalogue.stack.width() == w_before  # la grille garde toute la largeur
    # volet ancré à droite de la zone contenu
    assert catalogue.drawer.x() + catalogue.drawer.width() <= catalogue.width()
    assert catalogue.drawer.x() >= catalogue.width() - catalogue.drawer.width() - 20
    catalogue.filters_btn.setChecked(False)
    QTest.qWait(30)
    assert not catalogue.drawer.isVisible()


def test_filter_drawer_controls_aligned(app, catalogue):
    """Dans le volet ouvert, tous les labels ont la même largeur et tous les
    contrôles démarrent au même x (formulaire aligné) — géométrie réelle du layout."""
    from PySide6.QtWidgets import QLabel, QWidget
    from PySide6.QtCore import Qt
    catalogue.resize(1000, 700)
    catalogue.filters_btn.setChecked(True)
    QTest.qWait(150)
    pairs = [pr for pr in catalogue.drawer.findChildren(QWidget, "filterPair")
             if not catalogue.advanced_panel.isAncestorOf(pr)]  # colonne principale seule
    assert len(pairs) >= 6
    xs, widths = set(), set()
    for pair in pairs:
        lab = pair.findChild(QLabel, "filterLabel")
        ctrls = [w for w in pair.findChildren(QWidget, "", Qt.FindDirectChildrenOnly) if w is not lab]
        assert lab is not None and len(ctrls) == 1
        widths.add(lab.width())
        xs.add(ctrls[0].x())
    assert len(widths) == 1, f"labels de largeurs différentes: {widths}"
    assert len(xs) == 1, f"contrôles non alignés: x={xs}"


def test_filters_btn_badge_counts_active_filters(app, catalogue):
    """Le bouton « Filtres » affiche le nombre de filtres actifs entre parenthèses."""
    assert catalogue.filters_btn.text() == "Filtres"
    gidx = next(i for i in range(catalogue.genre_filter.count())
                if catalogue.genre_filter.itemData(i) == 28)
    catalogue.genre_filter.setCurrentIndex(gidx)
    QTest.qWait(30)
    assert catalogue.filters_btn.text() == "Filtres (1)"
    catalogue.genre_filter.setCurrentIndex(0)
    QTest.qWait(30)
    assert catalogue.filters_btn.text() == "Filtres"



def test_genres_retried_when_daemon_down_at_init(app, tmp_path, monkeypatch):
    """Régression : le daemon démarre APRÈS la MainWindow (app.py) -> le 1er fetch
    /api/{kind}/genres échoue au __init__ du widget (signal failed avalé). Le retry
    via ensure_genres() (ouverture d'onglet / daemon prêt) doit peupler la combo."""
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)

    class DownClient(FakeClient):
        def genres(self, kind):
            raise DaemonError("daemon absent au démarrage de l'app")

    w = CatalogueWidget(DownClient(), kind="movies")
    w.show()
    _wait_genres(w)
    assert w.genre_filter.count() == 1  # seul « Tous les genres » : symptôme du bug

    w.client = FakeClient()  # le daemon est maintenant joignable
    w.ensure_genres()        # retry (n'existe pas encore -> test rouge)
    _wait_genres(w)
    assert w.genre_filter.count() > 1
    ids = [w.genre_filter.itemData(i) for i in range(w.genre_filter.count())]
    assert 28 in ids
    w.ensure_genres()  # idempotent : pas de nouveau worker
    assert w.genre_filter.count() > 1
    w.stop()
    w.close()
    w.deleteLater()


def test_catalogue_grid_dynamic_cards_and_compact_pager(app, catalogue):
    """Grille pleine largeur + pager compact en haut (2026-12-13)."""
    from PySide6.QtCore import QSize

    from pitare.i18n import tr

    w = catalogue
    w.resize(1400, 800)
    QTest.qWait(60)
    app.processEvents()
    assert w.grid.card_size() == w.grid.iconSize()
    assert w.grid.card_size().width() > 200
    item = w.grid.item(0)
    assert item is not None
    assert item.sizeHint() == w.grid.card_size() + QSize(4, 4)
    assert w.prev_btn.text() == "" and w.next_btn.text() == ""
    assert w.prev_btn.toolTip() == tr("pager.prev")
    assert w.page_label.text() == tr("pager.page_short").format(cur=1, total=1)
    assert w.isAncestorOf(w.prev_btn) and w.isAncestorOf(w.page_label)
    assert w.prev_btn.isVisibleTo(w) and w.page_label.isVisibleTo(w) and w.next_btn.isVisibleTo(w)


def test_card_open_is_debounced(app, catalogue):
    """Un double-clic emet clicked x2 + itemActivated : une seule fiche doit s'ouvrir."""
    opened = []
    catalogue.open_media.connect(opened.append)
    catalogue.grid.setCurrentRow(0)
    catalogue._on_open()
    catalogue._on_open()
    assert len(opened) == 1
