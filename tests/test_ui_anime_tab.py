"""Tests de l'onglet Anime (catalogue TMDB discover uniquement, depuis 2026-12-17).

Deterministes : le client daemon est un FakeTmdbClient (discover_page/discover_params/
genres factices), aucun appel reseau. AniList n'existe plus : aucune section ni source
AniList n'est testee ici.
"""

import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication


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


def _wait_worker(w, timeout=10.0):
    import time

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
    """Client daemon factice : caps « daemon récent » (patch 0004+0005+0006) par défaut."""

    def search(self, q, t):
        return []

    def discover_params(self):
        return {"movies": ["with_genres", "with_cast"],
                "shows": ["with_genres", "with_keywords", "air_date.gte", "anime_pool"],
                "sort_by": {"movies": ["popularity.desc"],
                            "shows": ["popularity.desc", "last_air_date.desc"]}}


def _tmdb_item(i):
    from pitare.daemon.client import TorrentResult

    return TorrentResult(title=f"Anime TMDB {i}", uri="", media_type="show",
                         extra={"id": 1000 + i, "tmdb_id": 1000 + i, "poster": "",
                                "vote_average": 8.0, "year": 2025})


class FakeTmdbClient(FakeClient):
    """Client factice avec discover_page enregistré (24 items/page, 3 pages, 70 résultats)."""

    def __init__(self, caps=None, total_pages=3, total_results=70):
        self._caps = caps if caps is not None else FakeClient().discover_params()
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
        return [{"id": 16, "name": "Animation"}, {"id": 28, "name": "Action"},
                {"id": 35, "name": "Comedy"}]


def _list_index(key):
    import pitare.ui.anime_tab as at

    return [i for i, (k, _p) in enumerate(at.LISTS) if k == key][0]


def _make_tab(client, tmp_path):
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(client, cache_dir=tmp_path)
    assert _wait_worker(w)
    return w


def _teardown(w):
    w.stop()
    w.loader.stop()
    w.deleteLater()


def test_default_list_is_tmdb_recent(app, tmp_path):
    """Onglet animes : la liste par defaut est 'TMDB · Sorties récentes' (index 0)."""
    import pitare.ui.anime_tab as at

    assert at.LISTS[0][0] == "anime.list.tmdb_recent"
    assert len(at.LISTS) == 4  # 4 listes TMDB, aucune entrée AniList
    w = _make_tab(FakeTmdbClient(), tmp_path)
    assert w.list_filter.currentIndex() == 0
    _teardown(w)


def test_tmdb_list_calls_discover_with_anime_params(app, tmp_path):
    import pitare.ui.anime_tab as at

    client = FakeTmdbClient()
    w = _make_tab(client, tmp_path)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_recent"))
    assert _wait_worker(w)
    assert client.discover_calls, "discover_page attendu"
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
    _teardown(w)


def test_tmdb_movies_list_uses_movies_kind(app, tmp_path):
    client = FakeTmdbClient()
    w = _make_tab(client, tmp_path)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_movies"))
    assert _wait_worker(w)
    assert client.discover_calls and client.discover_calls[-1]["kind"] == "movies"
    assert client.discover_calls[-1]["params"]["with_keywords"] == "210024"
    _teardown(w)


def test_sort_combo_syncs_with_list_preset(app, tmp_path):
    """Changer de liste TMDB synchronise la combo tri sur le preset de la liste."""
    w = _make_tab(FakeTmdbClient(), tmp_path)
    assert w.sort_filter.currentData() == "last_air_date.desc"  # preset tmdb_recent
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_popular"))
    assert _wait_worker(w)
    assert w.sort_filter.currentData() == "popularity.desc"
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_top"))
    assert _wait_worker(w)
    assert w.sort_filter.currentData() == "vote_average.desc"
    _teardown(w)


def test_next_page_fetches_discover_page_2_with_same_params(app, tmp_path):
    """Pagination serveur : '›' sur la dernière page client fetch la page 2 discover
    avec exactement les mêmes params (filtres UI inclus) que la page 1."""
    client = FakeTmdbClient()
    w = _make_tab(client, tmp_path)
    client.discover_calls.clear()
    w._next_page()
    assert _wait_worker(w)
    assert len(client.discover_calls) == 1
    call = client.discover_calls[-1]
    assert call["page"] == 2
    assert call["params"]["with_keywords"] == "210024"  # base anime conservée
    assert len(w.entries) == 48  # 2 pages append
    _teardown(w)


def test_tmdb_collect_filters_mapping(app, tmp_path):
    """Mapping filtres UI -> params discover (whitelist daemon 0003+0004, mesuré en live)."""
    from pitare.i18n import tr

    w = _make_tab(FakeTmdbClient(), tmp_path)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_popular"))
    assert _wait_worker(w)

    assert w._tmdb_collect_filters() == {"sort_by": "popularity.desc"}  # preset = filtre
    w.year_filter.setCurrentIndex(w.year_filter.findText("2024"))
    f = w._tmdb_collect_filters()
    assert f["date.gte"] == "2024" and f["date.lte"] == "2024"
    w.year_filter.setCurrentIndex(w.year_filter.findText("2010s"))
    f = w._tmdb_collect_filters()
    assert f["date.gte"] == "2010" and f["date.lte"] == "2020"
    w.year_filter.setCurrentIndex(w.year_filter.findText(tr("anime.filter.year.before1990")))
    f = w._tmdb_collect_filters()
    assert "date.gte" not in f and f["date.lte"] == "1990"
    w.year_filter.setCurrentIndex(0)
    w.rating_filter.setCurrentIndex(w.rating_filter.findData(8.0))
    assert w._tmdb_collect_filters()["vote_average.gte"] == "8.0"
    w.sort_filter.setCurrentIndex(w.sort_filter.findData("vote_average.desc"))
    assert w._tmdb_collect_filters()["sort_by"] == "vote_average.desc"
    w.country_filter.setCurrentIndex(w.country_filter.findData("JP"))
    w.language_filter.setCurrentIndex(w.language_filter.findData("ja"))
    f = w._tmdb_collect_filters()
    assert f["with_origin_country"] == "JP" and f["with_original_language"] == "ja"
    _teardown(w)


def test_tmdb_collect_filters_genres_in_not(app, tmp_path):
    """Genre mode in -> with_genres='16,<ids>' (AND avec Animation) ; mode not -> without_genres."""
    w = _make_tab(FakeTmdbClient(), tmp_path)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_popular"))
    assert _wait_worker(w)
    w.genre_picker.set_genres([("Action", 28), ("Comedy", 35)])
    w.genre_picker.set_checked([28, 35])
    w.genre_picker.set_mode("in")
    assert w._tmdb_collect_filters()["with_genres"] == "16,28,35"
    w.genre_picker.set_mode("not")
    f = w._tmdb_collect_filters()
    assert f["without_genres"] == "28,35" and "with_genres" not in f
    _teardown(w)


def test_reload_tmdb_merges_ui_filters_over_preset(app, tmp_path):
    """Les filtres UI sont fusionnés dans les params discover ; le sort UI prime sur le preset."""
    client = FakeTmdbClient()
    w = _make_tab(client, tmp_path)
    assert client.discover_calls[-1]["params"]["sort_by"] == "last_air_date.desc"  # preset 0005
    client.discover_calls.clear()
    w.sort_filter.setCurrentIndex(w.sort_filter.findData("vote_average.desc"))
    w.rating_filter.setCurrentIndex(w.rating_filter.findData(8.0))
    assert _wait_worker(w)
    p = client.discover_calls[-1]["params"]
    assert p["sort_by"] == "vote_average.desc"                        # filtre UI prime sur le preset
    assert p["vote_average.gte"] == "8.0"                           # filtre note ajouté
    assert p["with_genres"] == "16" and p["with_keywords"] == "210024"  # base anime conservée
    assert "air_date.gte" in p and "vote_count.gte" not in p        # preset « récentes » conservé
    _teardown(w)


def test_tmdb_recent_falls_back_to_popularity_without_patch_0005(app, tmp_path):
    """Daemon < patch 0005 : la liste « Sorties récentes » retombe sur popularity.desc
    et la combo tri n'offre pas l'option 'Dernier épisode'."""
    import pitare.ui.anime_tab as at

    caps = {"movies": ["with_genres"],
            "shows": ["with_genres", "with_keywords", "air_date.gte"],
            "sort_by": {"movies": ["popularity.desc"], "shows": ["popularity.desc"]}}
    client = FakeTmdbClient(caps=caps)
    w = _make_tab(client, tmp_path)
    assert w._tmdb_last_air is False
    w.reload()  # tmdb_recent est la liste par défaut : rechargement forcé
    assert _wait_worker(w)
    assert client.discover_calls[-1]["params"]["sort_by"] == "popularity.desc"
    assert w.sort_filter.findData("last_air_date.desc") == -1  # option masquée
    assert at._fallback_tmdb_sort("last_air_date.desc") == "popularity.desc"
    assert at._fallback_tmdb_sort("vote_average.desc") == "vote_average.desc"
    _teardown(w)


def test_tmdb_anime_pool_param_dropped_when_daemon_lacks_cap(app, tmp_path):
    """Daemon sans anime_pool dans /api/discover/params -> le param n'est PAS envoyé."""
    caps = {"movies": ["with_genres", "with_cast"],
            "shows": ["with_genres", "with_keywords", "air_date.gte"],  # PAS anime_pool
            "sort_by": {"movies": ["popularity.desc"],
                        "shows": ["popularity.desc", "last_air_date.desc"]}}
    client = FakeTmdbClient(caps=caps)
    w = _make_tab(client, tmp_path)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_popular"))
    assert _wait_worker(w)
    assert client.discover_calls, "discover_page attendu"
    assert "anime_pool" not in client.discover_calls[-1]["params"]
    assert w._anime_pool_ok is False
    _teardown(w)


def test_tmdb_origins_pool_param_and_reload(app, tmp_path):
    """set_origins met à jour anime_pool dans les params discover et recharge si changé."""
    client = FakeTmdbClient()
    w = _make_tab(client, tmp_path)
    w.list_filter.setCurrentIndex(_list_index("anime.list.tmdb_popular"))
    assert _wait_worker(w)
    assert client.discover_calls[-1]["params"]["anime_pool"] == "FR"
    client.discover_calls.clear()
    w.set_origins(["FR"])  # identique -> pas de reload
    assert _wait_worker(w)
    assert not client.discover_calls
    w.set_origins(["FR", "JP", "kr"])  # changé -> reload avec le nouveau pool
    assert _wait_worker(w)
    assert client.discover_calls[-1]["params"]["anime_pool"] == "FR,JP,KR"
    _teardown(w)


def test_daemon_too_old_shows_error_and_retry_without_crash(app, tmp_path):
    """Daemon sans patch 0004 (caps vides) : l'onglet affiche l'état erreur avec le
    bouton réessayer — aucun fallback AniList, aucun plantage."""
    from pitare.i18n import tr

    import pitare.ui.anime_tab as at

    client = FakeTmdbClient(caps={})  # daemon trop ancien -> 404 -> {}
    w = at.AnimeTab(client, cache_dir=tmp_path)
    assert _wait_worker(w)  # caps reçues (vides) -> _on_failed appelé
    assert w.retry_btn.isVisibleTo(w)
    assert tr("anime.tmdb.unavailable") in w.count_label.text()
    _teardown(w)


def test_ensure_discover_caps_retries_after_failed_first_fetch(app, tmp_path):
    """Le 1er fetch des caps au __init__ a pu échouer (daemon pas encore up) :
    ensure_discover_caps() retente quand le daemon est là, puis est idempotent."""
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
    w = _make_tab(client, tmp_path)
    assert w._caps_received is False or calls["n"] >= 1
    w.ensure_discover_caps()  # retente (daemon up maintenant)
    assert _wait_worker(w)
    assert calls["n"] == 2
    assert w._tmdb_discover is True
    w.ensure_discover_caps()  # idempotent : caps OK -> no-op
    assert _wait_worker(w)
    assert calls["n"] == 2, "pas de nouvel appel une fois les caps OK reçues"
    _teardown(w)


def test_caps_failure_preserves_last_air_sort_until_retry(app, tmp_path):
    """Daemon absent au 1er fetch caps : ne pas dégrader le tri en popularity.desc.

    Régression constatée dans pitare.log : le failed() appelait _on_discover_caps({}),
    qui retirait last_air_date.desc ; le retry réussissait ensuite en popularity.desc.
    """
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
    w = _make_tab(client, tmp_path)
    assert w.sort_filter.findData("last_air_date.desc") >= 0, "option de tri perdue après un simple daemon absent"
    client.discover_calls.clear()
    w.ensure_discover_caps()
    assert _wait_worker(w)
    assert calls["n"] == 2
    assert client.discover_calls[-1]["params"]["sort_by"] == "last_air_date.desc"
    _teardown(w)


def test_caps_failure_keeps_error_state_and_sort(app, tmp_path):
    """Une erreur HTTP du daemon reste visible, sans être interprétée comme « daemon ancien »."""
    from pitare.daemon.client import DaemonError

    client = FakeTmdbClient()

    def broken():
        raise DaemonError("erreur daemon (500)", status=500)

    client.discover_params = broken
    w = _make_tab(client, tmp_path)
    assert w._error_message, "erreur caps masquée"
    assert w.retry_btn.isVisibleTo(w)
    assert w.sort_filter.findData("last_air_date.desc") >= 0
    _teardown(w)


def test_ensure_genres_retries_after_failed_first_fetch(app, tmp_path):
    """Le retry daemon-ready doit aussi recharger les genres anime, pas seulement les caps."""
    from pitare.daemon.client import DaemonError

    client = FakeTmdbClient()
    calls = {"n": 0}
    real = client.genres

    def flaky(kind):
        calls["n"] += 1
        if calls["n"] == 1:
            raise DaemonError("daemon injoignable")
        return real(kind)

    client.genres = flaky
    w = _make_tab(client, tmp_path)
    assert w.genre_picker.genres() == []
    assert callable(getattr(w, "ensure_genres", None)), "AnimeTab.ensure_genres manquant"
    w.ensure_genres()
    assert _wait_worker(w)
    assert ("Action", 28) in w.genre_picker.genres()
    assert calls["n"] == 2
    w.ensure_genres()  # idempotent une fois le picker peuplé
    assert _wait_worker(w)
    assert calls["n"] == 2
    _teardown(w)


def test_genres_loaded_tmdb_ids(app, tmp_path):
    """Les genres chargés via client.genres(kind) alimentent le picker (id en UserRole)."""
    w = _make_tab(FakeTmdbClient(), tmp_path)
    genres = w.genre_picker.genres()
    assert ("Animation", 16) in genres and ("Action", 28) in genres
    _teardown(w)


def test_filter_chips_appear_when_filter_active_and_reset(app, tmp_path):
    """Un filtre actif (année) produit un chip ; le reset du chip remet le filtre à défaut."""
    w = _make_tab(FakeTmdbClient(), tmp_path)
    w.year_filter.setCurrentIndex(w.year_filter.findText("2024"))
    assert _wait_worker(w)
    chips = [c[0] for c in w.chips._chips] if hasattr(w.chips, "_chips") else []
    assert "year" in chips
    # clic sur le chip year -> retour à « Toutes »
    for key, _label, cb in getattr(w.chips, "_chips", []):
        if key == "year":
            cb()
            break
    assert w.year_filter.currentData() is None
    _teardown(w)


def test_open_media_signal_and_debounce(app, tmp_path):
    """Clic sur une carte -> signal open_media avec le TorrentResult ; double-clic = 1 émission."""
    import pitare.ui.anime_tab as at

    w = _make_tab(FakeTmdbClient(), tmp_path)
    got = []
    w.open_media.connect(lambda r: got.append(r))
    w.grid.setCurrentRow(0)
    w._on_open()
    w._on_open()  # même carte dans la fenêtre de debounce -> ignoré
    assert len(got) == 1
    QTest.qWait(600)
    w._on_open()
    assert len(got) == 2  # 3e appel après le délai -> accepté
    assert got[0].extra["tmdb_id"] == 1001
    _teardown(w)


def test_skeletons_shown_while_loading(app, tmp_path):
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeTmdbClient(), cache_dir=tmp_path)  # reload() dans __init__
    assert w.skeletons.isVisibleTo(w)  # chargement en cours, grille vide
    assert _wait_worker(w)
    assert not w.skeletons.isVisibleTo(w)  # résultats reçus -> skeletons cachés
    _teardown(w)


def test_stop_ends_running_worker(app, tmp_path):
    import pitare.ui.anime_tab as at

    w = at.AnimeTab(FakeTmdbClient(), cache_dir=tmp_path)
    w.reload()  # relance un worker
    w.stop()
    assert w._worker is None
    w.loader.stop()
    w.deleteLater()
