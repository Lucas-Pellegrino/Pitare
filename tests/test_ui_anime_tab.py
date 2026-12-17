"""Tests offscreen de l'onglet Anime (AniList -> grille de cards + filtres).

Deterministes : browse_anime / genre_collection sont remplaces par des fakes
qui repondent instantanement ; aucun appel reseau, aucun QThread bloquant.
"""

import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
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
        calls.append({"page": page, "per_page": per_page, "sort": sort, "search": search, "filters": dict(filters or {})})
        return _entries(5)

    def fake_browse_page(search="", page=1, per_page=24, sort="POPULARITY_DESC", filters=None, **k):
        calls.append({"page": page, "per_page": per_page, "sort": sort, "search": search, "filters": dict(filters or {})})
        return _entries(5), page < 3, 15

    monkeypatch.setattr(at, "browse_anime", fake_browse)
    monkeypatch.setattr(at, "browse_anime_page", fake_browse_page)
    monkeypatch.setattr(at, "genre_collection", lambda **k: ["Action", "Drama"])
    return calls


def _wait_worker(w, timeout=10.0):
    import time

    from PySide6.QtTest import QTest

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        workers = [x for x in (w._worker, getattr(w, "_genre_worker", None), getattr(w, "_caps_worker", None))
                   if x is not None and x.isRunning()]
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

    def discover_params(self):
        """Daemon « récent » (patch 0004 présent) par défaut dans les tests."""
        return {"movies": ["with_genres", "with_cast"],
                "shows": ["with_genres", "with_keywords", "air_date.gte", "anime_pool"]}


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
    _anilist(w)  # retour AniList : ces tests testent les filtres AniList
    browse_calls.clear()
    # on bloque les signaux : un seul reload une fois tous les filtres regles
    for widget in (w.format_filter, w.year_filter, w.rating_filter, w.tag_filter):
        widget.blockSignals(True)
    w.format_filter.setCurrentIndex(w.format_filter.findData("MOVIE"))
    w.year_filter.setCurrentIndex(w.year_filter.findText("2024"))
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
    _anilist(w)  # retour AniList : ces tests testent les filtres AniList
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
    _anilist(w)  # retour AniList : genres AniList (noms)
    labels = [lbl for lbl, _v in w.genre_picker.genres()]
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


def test_ui_anime_tab_open_media_is_debounced(app, browse_calls, tmp_path):
    """Un double-clic sur une carte anime n'ouvre qu'une seule fiche."""
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w._on_loaded(_entries(3))
    opened = []
    w.open_media.connect(opened.append)
    w.grid.setCurrentRow(0)
    w._on_open()
    w._on_open()
    assert len(opened) == 1
    w.stop()
    w.loader.stop()
    w.deleteLater()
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


def test_ui_anime_tab_year_combo_selects_exact_year(app, browse_calls, tmp_path):
    """A4 : le filtre annee est une combo ; choisir '2024' recharge avec seasonYear=2024."""
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _anilist(w)  # retour AniList : ces tests testent les filtres AniList
    browse_calls.clear()
    idx = w.year_filter.findText("2024")
    assert idx >= 0
    w.year_filter.setCurrentIndex(idx)
    assert _wait_worker(w)
    assert browse_calls and browse_calls[-1]["filters"].get("seasonYear") == 2024
    w.stop()
    w.loader.stop()
    w.deleteLater()

def test_ui_anime_tab_tag_filter_debounced(app, browse_calls, tmp_path):
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _anilist(w)  # retour AniList : ces tests testent les filtres AniList
    browse_calls.clear()
    w.tag_filter.setText("isekai")
    assert browse_calls == []
    w._filter_timer.timeout.emit()
    _wait_worker(w)
    assert browse_calls and browse_calls[-1]["filters"].get("tag") == "isekai"
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_ui_anime_tab_reset_tag_single_reload(app, browse_calls, tmp_path):
    """Reset du chip tag : setText('') ne doit PAS re-armer le debounce -> 1 seul appel serveur."""
    import pitare.ui.anime_tab as at
    from PySide6.QtTest import QTest

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _anilist(w)  # retour AniList
    w.tag_filter.setText("isekai")
    w._filter_timer.stop()  # desamorce le debounce reel
    w._filter_timer.timeout.emit()  # simule le debounce ecoule -> 1 appel avec le tag
    _wait_worker(w)
    assert browse_calls and browse_calls[-1]["filters"].get("tag") == "isekai"
    browse_calls.clear()
    w._reset_tag()  # clic sur le chip : 1 seul reload attendu, pas un 2e via le timer
    _wait_worker(w)
    QTest.qWait(600)  # laisse un eventuel timer parasite se declencher (debounce = 400 ms)
    _wait_worker(w)
    assert len(browse_calls) == 1
    assert browse_calls[0]["filters"].get("tag") is None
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


def test_year_filter_is_combo_with_all_years_decades_before1990(app, browse_calls, tmp_path):
    """A4/A10 : le filtre Annee est une combo lisible : Toutes, 6 dernieres annees,
    decennies 2020s..1990s et 'Avant 1990'."""
    import datetime

    import pitare.ui.anime_tab as at
    from pitare.i18n import tr

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    texts = [w.year_filter.itemText(i) for i in range(w.year_filter.count())]
    assert texts[0] == tr("anime.filter.year.all")
    assert w.year_filter.itemData(0) is None
    y = datetime.date.today().year
    for yy in range(y, y - 6, -1):
        assert str(yy) in texts
    for d in ("2020s", "2010s", "2000s", "1990s"):
        assert d in texts
    assert tr("anime.filter.year.before1990") in texts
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

    def fake_browse_page(search="", page=1, per_page=24, sort="POPULARITY_DESC", filters=None, **k):
        calls.append({"page": page, "per_page": per_page, "sort": sort, "search": search, "filters": dict(filters or {})})
        gate.wait(5)  # bloque tant que le test ne l'a pas libéré
        return _entries(5), False, 5

    monkeypatch.setattr(at, "browse_anime", fake_browse)
    monkeypatch.setattr(at, "browse_anime_page", fake_browse_page)
    monkeypatch.setattr(at, "genre_collection", lambda **k: ["Action", "Drama"])

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    w.list_filter.setCurrentIndex(_list_index("anime.list.popular"))  # source AniList -> worker 1 bloqué sur gate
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


def test_next_page_fetches_anilist_page_2_when_client_page_exhausted(app, browse_calls, tmp_path, monkeypatch):
    """A2 : page client pleine + hasNextPage AniList -> vrai fetch de la page 2 cote serveur.
    A2b : le flag 'first' du tuple arrive dans le bon slot -> entrees APPENDEES (pas remplacees),
    _has_more/_total lus depuis hasNextPage/total de la page 2 (pas depuis total/flag)."""
    import pitare.ui.anime_tab as at

    def fake_browse_page(search="", page=1, per_page=24, sort="POPULARITY_DESC", filters=None, **k):
        browse_calls.append({"page": page, "per_page": per_page, "sort": sort, "search": search, "filters": dict(filters or {})})
        return _entries(5), page < 2, 47  # page 2 = derniere : hasNextPage False, total 47

    monkeypatch.setattr(at, "browse_anime_page", fake_browse_page)

    tab = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _anilist(tab)  # retour AniList : ces tests testent les filtres AniList
    browse_calls.clear()
    tab.entries = _entries(24)  # PAGE_SIZE=24 : la page client 0 est pleine
    tab.page = 0
    tab._anilist_page = 1
    tab._has_more = True
    tab._next_page()
    assert _wait_worker(tab)
    assert any(c.get("page") == 2 for c in browse_calls), browse_calls
    # etat post-fetch : la page 2 est APPENDUE a la grille (24 + 5), has_more False, total 47
    assert len(tab.entries) == 24 + 5, len(tab.entries)
    assert tab._has_more is False
    assert tab._total == 47
    assert tab.page == 1, "la page fetchée doit être affichée directement (un seul clic sur ›)"
    tab.stop()
    tab.loader.stop()
    tab.deleteLater()


def test_tmdb_next_page_displays_fetched_page_directly(app, browse_calls, tmp_path):
    """Régression 2026-12-14 : › sur la dernière page chargée fetch la page serveur suivante
    ET l'affiche en un seul clic (avant : il fallait 2 clics, la 1re page restait affichée)."""
    import pitare.ui.anime_tab as at
    from pitare.i18n import tr

    client = FakeTmdbClient(total_pages=5, total_results=114)
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_recent"))
    _wait_worker(w)
    assert w.page == 0 and w.grid.count() == 24
    client.discover_calls.clear()
    w._next_page()  # page client pleine + has_more -> fetch page 2 serveur
    assert _wait_worker(w)
    assert client.discover_calls[-1]["page"] == 2
    assert w.page == 1, "la page 2 fetchée doit être affichée directement"
    assert w.grid.count() == 24
    assert w.page_label.text() == tr("pager.page_short").format(cur=2, total=2)
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_tmdb_next_page_keeps_same_params_as_page1(app, browse_calls, tmp_path):
    """Régression 2026-12-14 : la page 2+ TMDB part avec les MÊMES params que la page 1
    (preset + filtres UI fusionnés) — avant, _next_page repartait de _tmdb_request() seul
    et perdait les filtres UI actifs (note/tri/pays/langue/année)."""
    import pitare.ui.anime_tab as at

    client = FakeTmdbClient(total_pages=5, total_results=114)
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_recent"))
    _wait_worker(w)
    w.rating_filter.setCurrentIndex(w.rating_filter.findData(8.0))  # filtre UI actif -> reload page 1
    assert _wait_worker(w)
    page1 = dict(client.discover_calls[-1]["params"])
    assert page1.get("vote_average.gte") == "8.0"
    client.discover_calls.clear()
    w._next_page()
    assert _wait_worker(w)
    call2 = client.discover_calls[-1]
    assert call2["page"] == 2
    p2 = dict(call2["params"])
    assert p2 == page1, f"page 2 params identiques à page 1 (hors page) : {p2} vs {page1}"
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_tmdb_next_page_displays_dreamland_card(app, browse_calls, tmp_path):
    """Dreamland (tmdb 204084) est page 2 index 19 côté serveur (mesuré 2026-12-14) : après un
    clic sur ›, la 20e card affichée porte bien le tmdb_id 204084 (identité, pas juste un nombre)."""
    import pitare.ui.anime_tab as at
    from pitare.daemon.client import MediaPage, TorrentResult

    client = FakeTmdbClient(total_pages=5, total_results=114)
    dreamland = TorrentResult(title="Dreamland", uri="", media_type="show",
                              extra={"id": 204084, "tmdb_id": 204084, "poster": ""})

    def discover_page(media_kind, params, page=1, limit=100):
        client.discover_calls.append({"kind": media_kind, "params": dict(params), "page": page, "limit": limit})
        if page == 2:
            items = [_tmdb_item(i) for i in range(25, 49)]
            items[19] = dreamland  # 20e card de la page 2 serveur
        else:
            items = [_tmdb_item(i) for i in range(1, 25)]
        return MediaPage(items=items, page=page, limit=limit, total_pages=5, total_results=114)

    client.discover_page = discover_page
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_recent"))
    _wait_worker(w)
    assert w.page == 0 and w.grid.count() == 24
    w._next_page()
    assert _wait_worker(w)
    assert w.page == 1 and w.grid.count() == 24
    r = w.grid.item(19).data(Qt.ItemDataRole.UserRole)
    assert r.extra["tmdb_id"] == 204084 and r.title == "Dreamland"
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_reload_replaces_entries_no_duplicates_when_first_page(app, tmp_path, monkeypatch):
    """A2c : reload (first=True) REMPLACE la grille : avec hasNextPage=False sur la page 1,
    le flag 'first' doit etre lu dans le bon slot -> len == taille de la page fake (pas 2x)."""
    import pitare.ui.anime_tab as at

    def fake_browse_page(search="", page=1, per_page=24, sort="POPULARITY_DESC", filters=None, **k):
        return _entries(5), False, 5  # page 1 seule : hasNextPage False, total 5

    monkeypatch.setattr(at, "browse_anime_page", fake_browse_page)
    monkeypatch.setattr(at, "browse_anime", lambda **k: _entries(5))
    monkeypatch.setattr(at, "genre_collection", lambda **k: ["Action", "Drama"])

    tab = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _anilist(tab)  # retour AniList
    tab.entries = _entries(5)  # ancienne grille simulee : 5 entrees deja presentes
    tab._render_page()
    tab.format_filter.setCurrentIndex(1)  # changement de filtre -> reload() (first=True)
    assert _wait_worker(tab)
    assert len(tab.entries) == 5, len(tab.entries)  # remplace : pas de doublons (pas 10)
    assert tab._has_more is False
    assert tab._total == 5
    tab.stop()
    tab.loader.stop()
    tab.deleteLater()


def test_year_combo_maps_decade_to_start_date_range(app, browse_calls, tmp_path):
    """A4 : '2020s' -> startDate_greater/lesser (FuzzyDateInt), pas seasonYear."""
    import pitare.ui.anime_tab as at

    tab = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _anilist(tab)  # retour AniList : ces tests testent les filtres AniList
    browse_calls.clear()
    idx = tab.year_filter.findText("2020s")
    assert idx >= 0
    tab.year_filter.setCurrentIndex(idx)
    assert _wait_worker(tab)
    f = browse_calls[-1]["filters"]
    assert f["startDate_greater"] == 20200000 and f["startDate_lesser"] == 20300000
    assert "seasonYear" not in f
    tab.stop()
    tab.loader.stop()
    tab.deleteLater()


def test_year_combo_exact_year_maps_to_seasonYear(app, browse_calls, tmp_path):
    """A4 : une annee exacte -> seasonYear, sans startDate_*."""
    import pitare.ui.anime_tab as at

    tab = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _anilist(tab)  # retour AniList : ces tests testent les filtres AniList
    browse_calls.clear()
    idx = tab.year_filter.findText("2024")
    assert idx >= 0
    tab.year_filter.setCurrentIndex(idx)
    assert _wait_worker(tab)
    f = browse_calls[-1]["filters"]
    assert f["seasonYear"] == 2024
    assert "startDate_greater" not in f and "startDate_lesser" not in f
    tab.stop()
    tab.loader.stop()
    tab.deleteLater()


def test_multi_genre_include_and_exclude(app, browse_calls, tmp_path):
    """A3 : multi-genres -> genre_in (mode inclure) / genre_not_in (mode exclure)."""
    import pitare.ui.anime_tab as at

    tab = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _anilist(tab)  # retour AniList : ces tests testent les filtres AniList
    browse_calls.clear()
    tab._set_checked_genres(["Action", "Aventure"], exclude=False)
    assert _wait_worker(tab)
    f = browse_calls[-1]["filters"]
    assert f["genre_in"] == ["Action", "Aventure"]
    assert "genre_not_in" not in f
    tab._set_checked_genres(["Hentai"], exclude=True)
    assert _wait_worker(tab)
    f = browse_calls[-1]["filters"]
    assert f["genre_not_in"] == ["Hentai"]
    assert "genre_in" not in f
    tab.stop()
    tab.loader.stop()
    tab.deleteLater()


def test_sort_combo_syncs_with_list_preset(app, browse_calls, tmp_path):
    """A5 : choisir la liste 'Mieux notes' synchronise la combo tri sur SCORE_DESC."""
    import pitare.ui.anime_tab as at

    tab = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(tab)
    idx = [key for key, *_ in at.LISTS].index("anime.list.top")
    tab.list_filter.setCurrentIndex(idx)
    assert _wait_worker(tab)
    assert tab.sort_filter.currentData() == "SCORE_DESC"
    tab.stop()
    tab.loader.stop()
    tab.deleteLater()


def test_filter_chips_appear_when_filter_active_and_reset(app, browse_calls, tmp_path):
    """Task 12 : filtre format TV -> 1 chip ; clic sur le chip -> format remis à
    « Tous » (index 0) et le chip disparaît (rechargement serveur inclus)."""
    from PySide6.QtWidgets import QPushButton

    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _anilist(w)  # retour AniList : aucun preset de tri actif
    assert w.chips.isHidden() or w.chips.count() == 0  # aucun filtre actif
    w.format_filter.setCurrentIndex(w.format_filter.findData("TV"))
    assert _wait_worker(w)
    btns = w.chips.findChildren(QPushButton, "chipSoft")
    assert len(btns) == 1
    assert btns[0].property("chipKey") == "format"
    btns[0].click()  # reset -> format_filter index 0 -> reload() (filtre serveur)
    assert w.format_filter.currentIndex() == 0
    assert _wait_worker(w)
    assert w.chips.count() == 0
    assert w.chips.isHidden()
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_anime_card_has_year_badge(app, browse_calls, tmp_path):
    """F5 : les cartes de l'onglet anime portent le badge annee (entry.year) en haut a droite."""
    import pitare.ui.anime_tab as at
    from PySide6.QtGui import QImage

    from pitare.ui.thumbnails import CARD_SIZE

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w._on_loaded(_entries(5))  # rendu synchrone ; Anime 1 -> year 2021
    item = w.grid.item(0)
    assert item is not None
    img = item.icon().pixmap(CARD_SIZE).toImage().convertToFormat(QImage.Format.Format_ARGB32)
    n = 0
    for x in range(CARD_SIZE.width() - 70, CARD_SIZE.width() - 6):
        for y in range(8, 32):
            c = img.pixelColor(x, y)
            if c.alpha() == 255 and c.red() > 240 and c.green() > 240 and c.blue() > 240:
                n += 1
    assert n > 5  # texte blanc du badge 2021 dans le coin haut-droite
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_grid_is_wrapping_grid(app, browse_calls, tmp_path):
    """La grille anime est une vraie grille row-major, pas un slider horizontal."""
    from PySide6.QtWidgets import QListWidget

    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    assert w.grid.flow() == QListWidget.Flow.LeftToRight
    assert w.grid.isWrapping() is True
    assert w.grid.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert w.grid.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_anime_filter_drawer_overlay(app, browse_calls, tmp_path):
    """Volet latéral anime : fermé par défaut, en surimpression (pas dans la layout),
    ouvert via le bouton « Filtres » ; la grille garde toute la largeur, le tri et les
    filtres vivent dans le volet."""
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    top = w.layout().itemAt(0).layout()  # QHBox : liste, recherche, stretch, compteur, Filtres, retry
    assert top is not None
    assert not w.drawer.isVisible()
    assert w.drawer.parentWidget() is w
    assert w.drawer.graphicsEffect() is None  # pas d'effet graphique (non peint sinon, voir catalogue)
    assert top.indexOf(w.list_filter) >= 0
    assert top.indexOf(w.search_edit) >= 0
    assert top.indexOf(w.count_label) >= 0
    assert top.indexOf(w.filters_btn) >= 0
    assert top.indexOf(w.sort_filter.parentWidget()) < 0  # tri dans le volet
    assert w.drawer.isAncestorOf(w.sort_filter)
    assert w.drawer.isAncestorOf(w.format_filter)
    assert w.drawer.isAncestorOf(w.chips)
    assert w.drawer.isAncestorOf(w.advanced_panel)
    w.show()
    w.resize(1000, 700)
    QTest.qWait(50)
    w_before = w.grid.width()
    w.filters_btn.setChecked(True)
    QTest.qWait(50)
    assert w.drawer.isVisible()
    assert w.grid.width() == w_before  # la grille ne bouge pas (overlay)
    assert w.drawer.x() + w.drawer.width() <= w.width()
    w.filters_btn.setChecked(False)
    QTest.qWait(30)
    assert not w.drawer.isVisible()
    w.stop()
    w.loader.stop()
    w.deleteLater()


# --- Source TMDB (patch daemon 0004) : listes « TMDB · … », jamais mélangées à AniList ---


def _tmdb_item(i):
    from pitare.daemon.client import TorrentResult

    return TorrentResult(title=f"Anime TMDB {i}", uri="", media_type="show",
                         extra={"id": 1000 + i, "tmdb_id": 1000 + i, "poster": "",
                                "vote_average": 8.0, "year": 2025})


class FakeTmdbClient(FakeClient):
    """Client factice avec capacités discover (patch 0004) + discover_page enregistré."""

    def __init__(self, caps=None, total_pages=3, total_results=70):
        self._caps = caps if caps is not None else {
            "movies": ["with_genres", "with_cast"],
            "shows": ["with_genres", "with_keywords", "air_date.gte", "anime_pool"],
            "sort_by": {"movies": ["popularity.desc", "vote_average.desc", "vote_count.desc",
                                   "release_date.desc", "title.asc"],
                        "shows": ["popularity.desc", "vote_average.desc", "vote_count.desc",
                                  "release_date.desc", "title.asc",
                                  "last_air_date.desc", "last_air_date.asc"]},
        }
        self._total_pages = total_pages
        self._total_results = total_results
        self.discover_calls = []

    def discover_params(self):
        return self._caps

    def discover_page(self, media_kind, params, page=1, limit=100):
        from pitare.daemon.client import MediaPage

        self.discover_calls.append({"kind": media_kind, "params": dict(params), "page": page, "limit": limit})
        items = [_tmdb_item(i) for i in range(1, 25)]
        return MediaPage(items=items, page=page, limit=limit,
                         total_pages=self._total_pages, total_results=self._total_results)

    def genres(self, media_kind):
        """Genres TMDB factices (shape client.genres : list[dict] id/name)."""
        return [{"id": 16, "name": "Animation"}, {"id": 28, "name": "Action"},
                {"id": 35, "name": "Comedy"}]


def _list_index(key):
    import pitare.ui.anime_tab as at

    return [i for i, (k, _s, _p) in enumerate(at.LISTS) if k == key][0]


def _anilist(w):
    """Passe la combo liste sur AniList 'popular' (le defaut est tmdb_recent)."""
    w.list_filter.setCurrentIndex(_list_index("anime.list.popular"))
    _wait_worker(w)


def test_default_list_is_tmdb_recent(app, browse_calls, tmp_path):
    """Onglet animes : la liste par defaut est la source TMDB 'sorties recentes'."""
    import pitare.ui.anime_tab as at

    assert at.LISTS[0][0] == "anime.list.tmdb_recent"
    assert at.LISTS[0][1] == "tmdb"
    w = at.AnimeTab(FakeTmdbClient(), cache_dir=tmp_path)
    assert w.list_filter.currentIndex() == 0
    w.stop(); w.loader.stop(); w.deleteLater()


def test_tmdb_recent_restored_when_caps_arrive_after_fallback(app, browse_calls, tmp_path):
    """Regression : au démarrage le daemon n'est pas encore up -> caps vides -> fallback
    auto sur AniList 'populaires'. Quand les caps arrivent ensuite (ouverture de l'onglet),
    la liste par défaut tmdb_recent doit etre restaurée (aucun choix utilisateur entre-temps)."""
    import pitare.ui.anime_tab as at

    client = FakeTmdbClient(caps={})  # 1er fetch caps : daemon absent -> caps vides
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)
    assert w.list_filter.currentIndex() == _list_index("anime.list.popular")  # fallback auto
    # le daemon démarre : caps complètes
    w._on_discover_caps(FakeTmdbClient()._caps)
    _wait_worker(w)
    assert w.list_filter.currentIndex() == 0  # tmdb_recent restauré
    assert client.discover_calls, "rechargement en source TMDB après restauration"
    w.stop(); w.loader.stop(); w.deleteLater()


def test_skeletons_shown_while_loading(app, browse_calls, tmp_path):
    """Onglet animes : skeletons visibles tant que la liste n'est pas arrivee."""
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeTmdbClient(), cache_dir=tmp_path)  # reload() dans __init__
    assert w.skeletons.isVisibleTo(w)  # chargement en cours, grille vide
    _wait_worker(w)
    assert not w.skeletons.isVisibleTo(w)  # resultats recus -> skeletons caches
    w.stop(); w.loader.stop(); w.deleteLater()


def test_tmdb_list_calls_discover_with_anime_params(app, browse_calls, tmp_path):
    import pitare.ui.anime_tab as at

    client = FakeTmdbClient()
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_recent"))
    _wait_worker(w)
    assert client.discover_calls, "discover_page attendu en source TMDB"
    last = client.discover_calls[-1]
    assert last["kind"] == "shows" and last["page"] == 1
    assert last["params"]["with_genres"] == "16"
    assert last["params"]["with_keywords"] == "210024"
    assert "air_date.gte" in last["params"] and "air_date.lte" in last["params"]
    assert "vote_count.gte" not in last["params"]  # plus de filtre votes (2026-12-14)
    assert last["params"]["anime_pool"] == "FR"       # pool origines par défaut
    assert last["params"]["sort_by"] == "last_air_date.desc"  # patch daemon 0005
    assert w.grid.count() == 24  # items TMDB rendus en cards
    r = w.grid.item(0).data(Qt.ItemDataRole.UserRole)
    assert r.title == "Anime TMDB 1" and r.extra["tmdb_id"] == 1001
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_tmdb_source_disables_anilist_filters_and_back(app, browse_calls, tmp_path):
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeTmdbClient(), cache_dir=tmp_path)
    _wait_worker(w)
    assert not w.search_edit.isEnabled() and not w.format_filter.isEnabled()  # TMDB (tmdb_recent) par défaut
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_popular"))
    _wait_worker(w)
    assert not w.search_edit.isEnabled()
    assert not w.format_filter.isEnabled()
    # filtres supportés par discover restent actifs en TMDB (spec 2026-12-13-anime-tmdb-filters)
    assert w.genre_picker.isEnabled() and w.sort_filter.isEnabled()
    assert w.year_filter.isEnabled() and w.rating_filter.isEnabled() and w.country_filter.isEnabled()
    w.list_filter.setCurrentIndex(_list_index("anime.list.popular"))  # retour AniList
    _wait_worker(w)
    assert w.search_edit.isEnabled() and w.format_filter.isEnabled()
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_tmdb_movies_list_uses_movies_kind(app, browse_calls, tmp_path):
    import pitare.ui.anime_tab as at

    client = FakeTmdbClient()
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_movies"))
    _wait_worker(w)
    assert client.discover_calls and client.discover_calls[-1]["kind"] == "movies"
    assert client.discover_calls[-1]["params"]["with_keywords"] == "210024"
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_tmdb_entries_disabled_when_daemon_too_old(app, browse_calls, tmp_path, monkeypatch):
    import pitare.ui.anime_tab as at

    client = FakeTmdbClient(caps={})  # daemon sans patch 0004 -> 404 -> {}
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)  # caps reçues
    client.discover_calls.clear()  # le 1er chargement (tmdb_recent, caps pas encore reçues) a pu fetcher
    model = w.list_filter.model()
    for key in ("anime.list.tmdb_recent", "anime.list.tmdb_popular",
                "anime.list.tmdb_top", "anime.list.tmdb_movies"):
        idx = _list_index(key)
        flags = model.item(idx).flags()
        assert not (flags & Qt.ItemFlag.ItemIsEnabled), f"{key} devrait être grisée"
        assert model.item(idx).toolTip() != ""
    # forcer la sélection d'une entrée TMDB -> retombe sur la 1re entrée activée (AniList)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_recent"))
    _wait_worker(w)
    assert w.list_filter.currentIndex() == _list_index("anime.list.popular")
    assert not client.discover_calls, "pas d'appel discover si daemon trop ancien"
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_tmdb_source_does_not_resolve_by_title(app, browse_calls, tmp_path, monkeypatch):
    import pitare.ui.anime_tab as at

    client = FakeTmdbClient()
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)

    def _boom(_entry):
        raise AssertionError("resolver.resolve ne doit pas être appelé en source TMDB")

    monkeypatch.setattr(w.resolver, "resolve", _boom)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_top"))
    _wait_worker(w)
    assert w.grid.count() == 24  # rendu direct depuis les items TMDB
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_ensure_discover_caps_retries_after_failed_first_fetch(app, browse_calls, tmp_path):
    """Le 1er fetch des caps au __init__ a pu échouer (daemon pas encore up) -> entrées
    TMDB grisées ; ensure_discover_caps() retente quand le daemon est là -> réactivées,
    puis idempotent (plus de nouvel appel une fois les caps OK reçues)."""
    import pitare.ui.anime_tab as at
    from pitare.daemon.client import DaemonError

    client = FakeTmdbClient()
    calls = {"n": 0}
    real = client.discover_params

    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise DaemonError("daemon injoignable")
        return real()

    client.discover_params = flaky
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)  # 1er caps échoue -> grisé
    model = w.list_filter.model()
    idx = _list_index("anime.list.tmdb_recent")
    assert not (model.item(idx).flags() & Qt.ItemFlag.ItemIsEnabled), "grisée après échec"
    w.ensure_discover_caps()  # retente (daemon up maintenant)
    _wait_worker(w)
    assert calls["n"] == 2
    assert model.item(idx).flags() & Qt.ItemFlag.ItemIsEnabled, "réactivée après retry"
    w.ensure_discover_caps()  # idempotent : caps OK -> no-op
    _wait_worker(w)
    assert calls["n"] == 2, "pas de nouvel appel une fois les caps OK reçues"
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_tmdb_source_enables_tmdb_filters_only(app, browse_calls, tmp_path):
    """En source TMDB : année/note/tri/genre/pays/langue actifs ; recherche + filtres sans
    équivalent discover grisés. Retour AniList : tout redevient actif."""
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeTmdbClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_popular"))
    _wait_worker(w)
    for wd in (w.year_filter, w.rating_filter, w.sort_filter, w.genre_picker,
               w.country_filter, w.language_filter, w.filters_btn, w.advanced_btn):
        assert wd.isEnabled(), f"{wd} devrait être actif en TMDB"
    for wd in (w.search_edit, w.format_filter, w.status_filter, w.source_filter,
               w.tag_filter, w.duration_filter, w.episodes_filter, w.adult_check):
        assert not wd.isEnabled(), f"{wd} devrait être grisé en TMDB"
    w.list_filter.setCurrentIndex(_list_index("anime.list.popular"))  # retour AniList
    _wait_worker(w)
    assert w.search_edit.isEnabled() and w.format_filter.isEnabled() and w.genre_picker.isEnabled()
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_tmdb_collect_filters_mapping(app, browse_calls, tmp_path):
    """Mapping filtres UI -> params discover (whitelist daemon 0003+0004, mesuré en live)."""
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeTmdbClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_popular"))
    _wait_worker(w)
    # à défaut : seul le tri TMDB par défaut est présent (preset = popularity.desc aussi)
    assert w._tmdb_collect_filters() == {"sort_by": "popularity.desc"}
    # année exacte
    w.year_filter.setCurrentIndex(w.year_filter.findText("2024"))
    f = w._tmdb_collect_filters()
    assert f["date.gte"] == "2024" and f["date.lte"] == "2024"
    # décennie
    w.year_filter.setCurrentIndex(w.year_filter.findText("2010s"))
    f = w._tmdb_collect_filters()
    assert f["date.gte"] == "2010" and f["date.lte"] == "2020"
    # avant 1990 : pas de date.gte
    from pitare.i18n import tr
    w.year_filter.setCurrentIndex(w.year_filter.findText(tr("anime.filter.year.before1990")))
    f = w._tmdb_collect_filters()
    assert "date.gte" not in f and f["date.lte"] == "1990"
    # note min
    w.year_filter.setCurrentIndex(0)
    w.rating_filter.setCurrentIndex(w.rating_filter.findData(8.0))
    assert w._tmdb_collect_filters()["vote_average.gte"] == "8.0"
    # tri TMDB
    w.sort_filter.setCurrentIndex(w.sort_filter.findData("vote_average.desc"))
    assert w._tmdb_collect_filters()["sort_by"] == "vote_average.desc"
    # pays + langue originale
    w.country_filter.setCurrentIndex(w.country_filter.findData("JP"))
    w.language_filter.setCurrentIndex(w.language_filter.findData("ja"))
    f = w._tmdb_collect_filters()
    assert f["with_origin_country"] == "JP" and f["with_original_language"] == "ja"
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_tmdb_collect_filters_genres_in_not(app, browse_calls, tmp_path):
    """Genre mode in -> with_genres='16,<ids>' (AND avec Animation) ; mode not -> without_genres."""
    import pitare.ui.anime_tab as at
    from PySide6.QtWidgets import QListWidgetItem

    w = at.AnimeTab(FakeTmdbClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_popular"))
    _wait_worker(w)
    w.genre_picker.set_genres([("Action", 28), ("Comedy", 35)])
    w.genre_picker.set_checked([28, 35])
    w.genre_picker.set_mode("in")
    assert w._tmdb_collect_filters()["with_genres"] == "16,28,35"
    w.genre_picker.set_mode("not")
    f = w._tmdb_collect_filters()
    assert f["without_genres"] == "28,35" and "with_genres" not in f
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_reload_tmdb_merges_ui_filters_over_preset(app, browse_calls, tmp_path):
    """Les filtres UI TMDB sont fusionnés dans les params discover ; le sort UI prime sur le preset."""
    import pitare.ui.anime_tab as at

    client = FakeTmdbClient()
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_recent"))  # preset air_days=30, min_votes=5, sort last_air_date.desc
    _wait_worker(w)
    assert client.discover_calls[-1]["params"]["sort_by"] == "last_air_date.desc"  # preset 0005
    client.discover_calls.clear()
    w.sort_filter.setCurrentIndex(w.sort_filter.findData("vote_average.desc"))
    w.rating_filter.setCurrentIndex(w.rating_filter.findData(8.0))
    assert _wait_worker(w)
    p = client.discover_calls[-1]["params"]
    assert p["sort_by"] == "vote_average.desc"                       # filtre UI prime sur le preset
    assert p["vote_average.gte"] == "8.0"                            # filtre note ajouté
    assert p["with_genres"] == "16" and p["with_keywords"] == "210024"  # base anime conservée
    assert "air_date.gte" in p and "vote_count.gte" not in p         # preset « récentes » conservé
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_tmdb_recent_falls_back_to_popularity_without_patch_0005(app, browse_calls, tmp_path):
    """Daemon < patch 0005 (last_air_date absent de /discover/params sort_by) : la liste
    « Sorties récentes » retombe sur popularity.desc et la combo tri n'offre pas l'option."""
    import pitare.ui.anime_tab as at

    caps = {"movies": ["with_genres"],
            "shows": ["with_genres", "with_keywords", "air_date.gte"],
            "sort_by": {"movies": ["popularity.desc"], "shows": ["popularity.desc"]}}
    client = FakeTmdbClient(caps=caps)
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)
    assert w._tmdb_last_air is False
    w.reload()  # tmdb_recent est déjà la liste par défaut (index 0) : rechargement forcé
    _wait_worker(w)
    assert client.discover_calls[-1]["params"]["sort_by"] == "popularity.desc"
    assert w.sort_filter.findData("last_air_date.desc") == -1  # option masquée
    # même si une valeur last_air_date arrive au filtre, le fallback s'applique
    assert at._fallback_tmdb_sort("last_air_date.desc") == "popularity.desc"
    assert at._fallback_tmdb_sort("vote_average.desc") == "vote_average.desc"
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_tmdb_anime_pool_param_dropped_when_daemon_lacks_cap(app, browse_calls, tmp_path):
    """Constat #13 : daemon sans anime_pool dans /api/discover/params -> le param n'est
    PAS envoyé (au lieu d'être ignoré silencieusement côté daemon)."""
    import pitare.ui.anime_tab as at

    caps = {"movies": ["with_genres", "with_cast"],
            "shows": ["with_genres", "with_keywords", "air_date.gte"],  # PAS anime_pool
            "sort_by": {"movies": ["popularity.desc"],
                        "shows": ["popularity.desc", "last_air_date.desc"]}}
    client = FakeTmdbClient(caps=caps)
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_popular"))
    _wait_worker(w)
    assert client.discover_calls, "discover_page attendu"
    assert "anime_pool" not in client.discover_calls[-1]["params"]
    assert w._anime_pool_ok is False
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_tmdb_origins_pool_param_and_reload(app, browse_calls, tmp_path):
    """set_origins met à jour anime_pool dans les params discover et recharge si changé."""
    import pitare.ui.anime_tab as at

    client = FakeTmdbClient()
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_popular"))
    _wait_worker(w)
    assert client.discover_calls[-1]["params"]["anime_pool"] == "FR"
    client.discover_calls.clear()
    w.set_origins(["FR"])  # identique -> pas de reload
    _wait_worker(w)
    assert not client.discover_calls
    w.set_origins(["FR", "JP", "kr"])  # changé -> reload avec le nouveau pool
    _wait_worker(w)
    assert client.discover_calls[-1]["params"]["anime_pool"] == "FR,JP,KR"
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_sort_combo_repopulated_per_source(app, browse_calls, tmp_path):
    """La combo tri est repeuplée selon la source : enums AniList <-> sort_by TMDB."""
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeTmdbClient(), cache_dir=tmp_path)
    _wait_worker(w)
    assert w.sort_filter.findData("popularity.desc") >= 0  # TMDB (tmdb_recent) au départ
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_popular"))
    _wait_worker(w)
    assert w.sort_filter.findData("popularity.desc") >= 0  # TMDB
    assert w.sort_filter.findData("last_air_date.desc") >= 0  # patch 0005
    assert w.sort_filter.findData("POPULARITY_DESC") == -1
    w.list_filter.setCurrentIndex(_list_index("anime.list.popular"))
    _wait_worker(w)
    assert w.sort_filter.findData("POPULARITY_DESC") >= 0
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_genres_tmdb_ids_in_userrole(app, browse_calls, tmp_path, monkeypatch):
    """En source TMDB, genre_list est peuplée depuis client.genres(kind) avec l'id TMDB
    en UserRole ; retour AniList : genre_collection (noms, pas d'id)."""
    import pitare.ui.anime_tab as at

    client = FakeTmdbClient()
    monkeypatch.setattr(client, "genres",
                        lambda kind: [{"id": 16, "name": "Animation"}, {"id": 28, "name": "Action"}],
                        raising=False)
    w = at.AnimeTab(client, cache_dir=tmp_path)
    _wait_worker(w)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_recent"))
    _wait_worker(w)
    items = dict(w.genre_picker.genres())
    assert items.get("Action") == 28 and items.get("Animation") == 16
    w.list_filter.setCurrentIndex(_list_index("anime.list.popular"))  # retour AniList
    _wait_worker(w)
    vals = [v for _b, v, _l in w.genre_picker._chips]
    assert len(vals) > 0 and all(isinstance(v, str) for v in vals)  # AniList : values = noms
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_anime_grid_dynamic_cards_fill_width(app, browse_calls, tmp_path):
    """Grille pleine largeur (2026-12-13) : cards dynamiques, sizeHint à la bonne taille,
    recomposition au resize ; pager compact dans la barre du haut."""
    from PySide6.QtCore import QSize

    import pitare.ui.anime_tab as at
    from pitare.i18n import tr

    w = at.AnimeTab(FakeClient(), cache_dir=tmp_path)
    _wait_worker(w)
    w._on_loaded(_entries(5))
    assert w.grid.card_size() == w.grid.iconSize()
    w.show()
    w.resize(1400, 800)
    QTest.qWait(60)
    app.processEvents()
    assert w.grid.card_size().width() > 200  # fenêtre large -> cards plus grosses que 200
    assert w.grid.iconSize() == w.grid.card_size()
    item = w.grid.item(0)
    assert item.sizeHint() == w.grid.card_size() + QSize(4, 4)  # refit appliqué aux items
    # pager compact : chevrons sans texte, label "1 / 1", widgets dans la barre du haut (parent = onglet)
    assert w.prev_btn.text() == "" and w.next_btn.text() == ""
    assert w.prev_btn.toolTip() == tr("pager.prev")
    assert w.page_label.text() == tr("pager.page_short").format(cur=1, total=1)
    assert w.prev_btn.parentWidget() is w and w.page_label.parentWidget() is w
    w.stop()
    w.loader.stop()
    w.close()
    w.deleteLater()
