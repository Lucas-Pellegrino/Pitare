"""Tests offscreen des filtres du catalogue (genre, annee, note min., tri note)."""

import os
import time

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import TorrentResult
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

    def __init__(self, pages=None):
        self.calls = 0
        self.log = []
        self.pages = pages or {}  # (kind, list_name, genre, year, page) -> list[TorrentResult]

    def list(self, kind, list_name, genre=None, year=None, page=1, limit=None):
        self.calls += 1
        self.log.append(("list", kind, list_name, genre, year, page, limit))
        if self.pages:
            return list(self.pages.get((kind, list_name, genre, year, page), []))
        return list(RESULTS)

    def trakt(self, kind, chart, page=1):
        self.calls += 1
        self.log.append(("trakt", kind, chart, page))
        return list(RESULTS)


def _wait_loaded(w, timeout=5.0):
    deadline = time.monotonic() + timeout
    while w._worker is not None and w._worker.isRunning() and time.monotonic() < deadline:
        w._worker.wait(100)
        QTest.qWait(20)
    QTest.qWait(50)


@pytest.fixture
def catalogue(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    w = CatalogueWidget(FakeClient())
    w.ensure_loaded()  # chargement lazy à l'ouverture de l'onglet
    w.show()
    _wait_loaded(w)
    yield w
    w.close()
    w.deleteLater()


def _titles(w):
    return [r.title for r in w._filtered()]


def test_no_filter_returns_all(app, catalogue):
    assert sorted(_titles(catalogue)) == ["Alpha", "Beta", "Gamma"]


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


def test_genre_filter_uses_server_by_genre(app, catalogue):
    """Le filtre genre part côté serveur : list_name=by_genre + params genre/year."""
    idx = next(i for i in range(catalogue.genre_filter.count())
               if catalogue.genre_filter.itemData(i) == 28)
    catalogue.genre_filter.setCurrentIndex(idx)
    _wait_loaded(catalogue)
    last = catalogue.client.log[-1]
    assert last[0] == "list" and last[2] == "by_genre" and last[3] == 28 and last[5] == 1


def test_year_filter_uses_server_param(app, catalogue):
    catalogue.year_filter.setText("2010")
    catalogue.year_filter.editingFinished.emit()  # le filtre année part à la validation
    _wait_loaded(catalogue)
    last = catalogue.client.log[-1]
    assert last[0] == "list" and last[2] == "by_genre" and last[4] == 2010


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
    client = FakeClient(pages={("movies", "popular", None, None, 1): page1,
                              ("movies", "popular", None, None, 2): page2})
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
        def list(self, *a, **k):
            gate.wait(5)  # bloque tant que le test ne l'a pas libéré
            return list(RESULTS)

    client = BlockingClient()
    w = CatalogueWidget(client)
    w.ensure_loaded()  # worker 1 démarre et bloque dans list()
    QTest.qWait(100)
    first = w._worker
    assert first is not None and first.isRunning()
    idx = next(i for i in range(w.genre_filter.count()) if w.genre_filter.itemData(i) == 28)
    w.genre_filter.setCurrentIndex(idx)  # déclenche reload() pendant que worker 1 tourne
    QTest.qWait(100)
    assert w._worker is not None and w._worker is not first  # un NOUVEAU worker a été lancé
    assert first in w._graveyard or first.cancelled  # l'ancien a été annulé proprement
    gate.set()
    _wait_loaded(w)
    w.stop(); w.close(); w.deleteLater()
