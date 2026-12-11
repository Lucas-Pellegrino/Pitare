"""Tests offscreen de l'onglet Anime (AniList -> grille de cards + filtres).

Deterministes : browse_anime / genre_collection sont remplaces par des fakes
qui repondent instantanement ; aucun appel reseau, aucun QThread bloquant.
"""

import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from pitare.anime import AnimeEntry


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen).

    QT_QPA_PLATFORM n'est posée que le temps de la creation de la QApplication.
    """
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def _entries(n):
    return [AnimeEntry(anilist_id=i, title=f"Anime {i}", year=2020 + i, cover="") for i in range(1, n + 1)]


@pytest.fixture
def browse_calls(monkeypatch):
    """Remplace browse_anime/genre_collection par des fakes + enregistre les appels."""
    import pitare.ui.anime_tab as at

    calls = []

    def fake_browse(page=1, per_page=24, sort="POPULARITY_DESC", search="", filters=None, **k):
        calls.append({"sort": sort, "search": search, "filters": dict(filters or {})})
        return _entries(5)

    monkeypatch.setattr(at, "browse_anime", fake_browse)
    monkeypatch.setattr(at, "genre_collection", lambda **k: ["Action", "Drama"])
    return calls


def _wait_worker(w, timeout=10.0):
    import time

    from PySide6.QtTest import QTest

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        workers = [x for x in (w._worker, getattr(w, "_genre_worker", None)) if x is not None and x.isRunning()]
        for x in workers:
            x.wait(100)
        QTest.qWait(20)  # pompe les signaux done (queued) -> _on_loaded/_on_genres
        if not workers:
            QTest.qWait(20)
            return True
    return False


class FakeClient:
    """Client daemon factice : aucune resolution TMDB (tmdb_id = 0)."""

    def search(self, q, t):
        return []


def test_ui_anime_tab_renders_cards(app, browse_calls, tmp_path):
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w._on_loaded(_entries(5))  # rendu synchrone
    assert w.grid.count() == 5
    r = w.grid.item(0).data(Qt.ItemDataRole.UserRole)
    assert r.extra["anime"] is True and r.extra["anilist_id"] == 1
    assert r.media_type == "show" and r.extra["tmdb_id"] == 0
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_ui_anime_tab_filters_mapped_to_graphql_args(app, browse_calls, tmp_path):
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    browse_calls.clear()
    # on bloque les signaux : un seul reload une fois tous les filtres regles
    for widget in (w.format_filter, w.year_filter, w.rating_filter, w.tag_filter):
        widget.blockSignals(True)
    w.format_filter.setCurrentIndex(w.format_filter.findData("MOVIE"))
    w.year_filter.setText("2024")
    w.rating_filter.setCurrentIndex(w.rating_filter.findData(8.0))
    w.tag_filter.setText("isekai")
    for widget in (w.format_filter, w.year_filter, w.rating_filter, w.tag_filter):
        widget.blockSignals(False)
    w.reload()
    _wait_worker(w)
    assert browse_calls, "un appel browse_anime attendu apres changement de filtre"
    last = browse_calls[-1]
    assert last["filters"]["format"] == "MOVIE"
    assert last["filters"]["seasonYear"] == 2024
    assert last["filters"]["averageScore_greater"] == 80
    assert last["filters"]["tag"] == "isekai"
    assert last["filters"]["isAdult"] is False  # case non cochee -> exclusion adulte
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_ui_anime_tab_search_passes_text(app, browse_calls, tmp_path):
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    browse_calls.clear()
    w.search_edit.setText("naruto")
    w._on_search()
    _wait_worker(w)
    assert browse_calls and browse_calls[-1]["search"] == "naruto"
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_ui_anime_tab_genres_loaded(app, browse_calls, tmp_path):
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    labels = [w.genre_filter.itemText(i) for i in range(w.genre_filter.count())]
    assert "Action" in labels and "Drama" in labels
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_ui_anime_tab_open_media_signal(app, browse_calls, tmp_path):
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w._on_loaded(_entries(3))
    received = []
    w.open_media.connect(received.append)
    w.grid.setCurrentRow(1)
    w._on_open()
    assert len(received) == 1 and received[0].extra["anilist_id"] == 2
    w.stop()
    w.loader.stop()
    w.deleteLater()


class _FakeSignal:
    def disconnect(self, *a):
        pass


class _FakeWorker:
    """Worker factice : stop() doit l'annuler coopérativement (cancelled=True), sans abort."""

    def __init__(self):
        self.done = _FakeSignal()
        self.failed = _FakeSignal()
        self._running = True
        self.cancelled = False

    def isRunning(self):
        return self._running

    def wait(self, ms):
        self._running = False

    def wait(self, ms):
        self._running = False
        return True


def test_current_season_matches_anilist_convention():
    """AniList: WINTER=jan-mars, SPRING=avr-juin, SUMMER=juil-sept, FALL=oct-dec.
    Decembre 2026 -> FALL 2026 (pas WINTER 2027, qui ne contient que des annonces)."""
    import datetime

    from pitare.ui.anime_tab import _SEASON_BY_MONTH, _current_season

    assert _SEASON_BY_MONTH[12] == "FALL"
    assert _SEASON_BY_MONTH[1] == "WINTER"
    assert _SEASON_BY_MONTH[7] == "SUMMER"
    year, season = _current_season()
    now = datetime.date.today()
    assert year == now.year  # jamais d'annee +1
    assert season == _SEASON_BY_MONTH[now.month]


def test_ui_anime_tab_stop_ends_running_worker(app, tmp_path):
    """Regression crash au lancement : stop() termine un worker en vol
    (sinon 'QThread: Destroyed while running' -> abort du process)."""
    import pitare.ui.anime_tab as at

    w = at.AnimeTab.__new__(at.AnimeTab)  # sans __init__ (pas de worker reel)
    worker = _FakeWorker()
    w._worker = worker
    w._genre_worker = None
    w.stop()
    assert w._worker is None
    assert worker.cancelled is True  # annulation coopérative, jamais terminate()


def test_ui_anime_tab_year_filter_debounced(app, browse_calls, tmp_path):
    """M4 : textChanged sur le filtre annee ne declenche pas reload a chaque
    touche — un QTimer de 400 ms debounce avant l'appel reel."""
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    browse_calls.clear()
    w.year_filter.setText("2024")
    assert browse_calls == []  # debounce : aucun appel immediat
    w._filter_timer.timeout.emit()  # simule l'expiration du timer
    _wait_worker(w)
    assert browse_calls and browse_calls[-1]["filters"].get("seasonYear") == 2024
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_ui_anime_tab_tag_filter_debounced(app, browse_calls, tmp_path):
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    browse_calls.clear()
    w.tag_filter.setText("isekai")
    assert browse_calls == []
    w._filter_timer.timeout.emit()
    _wait_worker(w)
    assert browse_calls and browse_calls[-1]["filters"].get("tag") == "isekai"
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_ui_anime_tab_clears_grid_while_loading(app, browse_calls, tmp_path):
    """m17 : pendant un rechargement AniList, l'ancienne grille est videe."""
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w._on_loaded(_entries(5))
    assert w.grid.count() == 5
    w.reload()
    assert w.grid.count() == 0
    _wait_worker(w)
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_year_filter_placeholder_and_width(app, browse_calls, tmp_path):
    """A10 : le champ Année de la barre de filtres est lisible (placeholder
    '2024', largeur >= 90px — il était tronqué à 'ex…')."""
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    assert w.year_filter.placeholderText() == "2024"
    assert w.year_filter.maximumWidth() >= 90
    w.stop()
    w.loader.stop()
    w.deleteLater()

def test_reload_during_running_worker_restarts_with_latest_state(app, tmp_path, monkeypatch):
    """A1 : un filtre change pendant un chargement AniList en cours ne doit pas
    etre ignore : l'ancien worker est annulé et un NOUVEAU worker est relancé
    avec le nouvel état des filtres (dernier état gagne)."""
    import threading

    from PySide6.QtTest import QTest

    import pitare.ui.anime_tab as at

    gate = threading.Event()
    calls = []

    def fake_browse(page=1, per_page=24, sort="POPULARITY_DESC", search="", filters=None, **k):
        calls.append({"sort": sort, "search": search, "filters": dict(filters or {})})
        gate.wait(5)  # bloque tant que le test ne l'a pas libéré
        return _entries(5)

    monkeypatch.setattr(at, "browse_anime", fake_browse)
    monkeypatch.setattr(at, "genre_collection", lambda **k: ["Action", "Drama"])

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)  # __init__ lance reload() -> worker 1 bloqué
    QTest.qWait(100)
    first = w._worker
    assert first is not None and first.isRunning()
    w.format_filter.setCurrentIndex(1)  # "TV" : déclenche reload() pendant que worker 1 tourne
    QTest.qWait(100)
    assert w._worker is not None and w._worker is not first  # un NOUVEAU worker a été lancé
    assert first in w._graveyard or first.cancelled  # l'ancien a été annulé proprement
    gate.set()
    assert _wait_worker(w)
    assert len(calls) >= 2  # le nouveau worker a bien ré-appelé browse_anime
    assert calls[-1]["filters"].get("format") == "TV"  # ... avec le nouvel état des filtres
    w.stop()
    w.loader.stop()
    w.deleteLater()
