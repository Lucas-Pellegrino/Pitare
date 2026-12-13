"""Tests offscreen : sections repliables de la recherche + garde anti double lancement.

- un double-clic sur la table torrents ne doit emettre play_requested qu'une fois
  (Qt emet doubleClicked ET cellActivated pour un meme double-clic)
- les sections de resultats sont repliables (chevron) ; les sections catalogue
  affichent une ligne horizontale scrollable (carrousel) avec un mode grille
"""

import os
import time

import pytest
from PySide6.QtCore import QModelIndex
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QListWidget

from pitare.daemon.client import ElementumClient, TorrentResult


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


@pytest.fixture(autouse=True)
def _no_anime_network(monkeypatch):
    import pitare.ui.search_tab as st

    monkeypatch.setattr(st, "search_anime", lambda *a, **k: [])


class FakeSession:
    def __init__(self, routes):
        self.routes = routes
        self.requests = []  # historique {"method", "url", "params"} pour verifier les appels

    def request(self, method, url, params=None, json=None, timeout=None, stream=False):
        self.requests.append({"method": method, "url": url, "params": dict(params or {})})
        for route in self.routes:
            if not url.endswith(route[0]):
                continue
            payload = route[1](params) if callable(route[1]) else route[1]

            class Resp:
                status_code = 200
                headers = {}

                def json(self):
                    return payload

            return Resp()
        raise AssertionError(f"route inconnue: {url}")


def wait_search(tab, timeout=5.0):
    deadline = time.monotonic() + timeout
    while tab._workers and time.monotonic() < deadline:
        for w in list(tab._workers.values()):
            if w.isRunning():
                w.wait(200)
        QTest.qWait(20)
    QTest.qWait(50)
    return not tab._workers and not tab._loading


def _default_search_payload(params=None):
    """Reponse /api/search paginee (MediaItemPage) : page 1 = 2 films, page 2 = 1 film + 1 serie."""
    params = params or {}
    page = int(params.get("page", 1) or 1)
    if page <= 1:
        items = [
            {"type": "movie", "tmdb_id": 603, "title": "The Matrix", "year": 1999, "rating": 8.7, "genre_ids": [28]},
            {"type": "movie", "tmdb_id": 604, "title": "The Matrix Reloaded", "year": 2003, "rating": 7.2, "genre_ids": [28]},
        ]
    else:
        items = [
            {"type": "movie", "tmdb_id": 605, "title": "The Matrix Revolutions", "year": 2003, "rating": 6.6, "genre_ids": [28]},
            {"type": "show", "tmdb_id": 606, "title": "The Matrix Series", "year": 2024, "rating": 7.5, "genre_ids": [18]},
        ]
    return {"items": items, "page": page, "limit": 20, "total_pages": 2, "total_results": 35}


def make_tab(search_payload=None):
    from pitare.ui.search_tab import SearchTab

    payload = _default_search_payload if search_payload is None else search_payload
    routes = [
        ("/api/search", payload),
        ("/api/movies/genres", [{"id": 28, "name": "Action"}, {"id": 18, "name": "Drame"},
                                {"id": 35, "name": "Comédie"}]),
        ("/api/shows/genres", [{"id": 10759, "name": "Action & Aventure"}, {"id": 18, "name": "Drame"}]),
        ("/api/search/torrents", [
            {"uri": "magnet:?xt=urn:btih:" + "a" * 40, "name": "Zeta.1080p", "resolution": "1080p",
             "size_bytes": 100, "seeds": 5, "info_hash": "a" * 40},
        ]),
    ]
    tab = SearchTab(ElementumClient(session=FakeSession(routes)))
    tab.current_query = "matrix"
    tab._on_search()
    assert wait_search(tab)
    return tab


def make_media(title, media_type, rating=None, year=None, genres=None, tmdb_id=None):
    extra = {}
    if rating is not None:
        extra["rating"] = rating
    if year is not None:
        extra["year"] = year
    if genres is not None:
        extra["genres"] = genres
    if tmdb_id is not None:
        extra["tmdb_id"] = tmdb_id
    return TorrentResult(title=title, uri="", media_type=media_type, extra=extra)


def _search_calls(tab):
    return [r for r in tab.client._session.requests if r["url"].endswith("/api/search")]


# --- anti double lancement ---------------------------------------------------


def test_raw_table_double_click_emits_play_once(app):
    """Qt emet doubleClicked ET cellActivated pour un meme double-clic :
    une seule lecture doit etre demandee."""
    tab = make_tab()
    played = []
    tab.play_requested.connect(played.append)
    tab.table.setCurrentCell(0, 0)
    tab.table.doubleClicked.emit(QModelIndex())
    tab.table.cellActivated.emit(0, 0)
    assert len(played) == 1


def test_open_handlers_debounced(app):
    """Deux appels rapproches du meme handler (double-clic) : un seul traitement."""
    tab = make_tab()
    played = []
    tab.play_requested.connect(played.append)
    tab.table.setCurrentCell(0, 0)
    tab._on_open_raw()
    tab._on_open_raw()
    assert len(played) == 1


def test_play_ignored_while_handshake_running(app, monkeypatch):
    """MainWindow._play ignore un second lancement si un handshake est deja en cours."""
    from pitare.config import load_settings
    from pitare.player import Player
    from pitare.ui.main_window import MainWindow

    client = ElementumClient(session=FakeSession([
        ("/api/system/info", {"version": "stub"}),
        ("/api/providers", []),
        ("/api/torrents", {"torrents": []}),
        ("/api/search", {"items": []}),
        ("/api/movies/lists/popular", {"items": []}),
        ("/api/shows/lists/popular", {"items": []}),
    ]))
    window = MainWindow(load_settings(), client, Player("mpv"))
    window.settings.ask_subtitle_language = False  # pas de dialogue modal en test
    started = []
    monkeypatch.setattr(window, "_start_play_worker", lambda *a, **k: started.append(a))

    class Running:
        def isRunning(self):
            return True

    window._play_worker = Running()
    window._play(TorrentResult(title="X", uri="magnet:?xt=urn:btih:" + "b" * 40, media_type="movie"))
    assert started == []  # handshake en cours : on ignore
    window._play_worker = None
    window._play(TorrentResult(title="X", uri="magnet:?xt=urn:btih:" + "b" * 40, media_type="movie"))
    assert len(started) == 1
    window._stop_play_workers()
    window.close()
    window.deleteLater()
    QTest.qWait(50)


# --- sections repliables + carrousel -----------------------------------------


def test_catalog_section_collapsible(app):
    tab = make_tab()
    assert tab.grid.count() == 2
    assert tab.sec_media.isVisibleTo(tab)
    tab.sec_media.set_collapsed(True)
    assert tab.sec_media.is_collapsed()
    assert not tab.grid.isVisibleTo(tab)  # contenu masque
    assert tab.sec_media.header.isVisibleTo(tab)  # le header reste visible
    tab.sec_media.set_collapsed(False)
    assert not tab.sec_media.is_collapsed()
    assert tab.grid.isVisibleTo(tab)


def test_catalog_section_defaults_to_carousel_row(app):
    """Section catalogue : une seule ligne de cards scrollable horizontalement."""
    from pitare.ui.thumbnails import CARD_SIZE

    tab = make_tab()
    assert tab.grid.flow() == QListWidget.Flow.LeftToRight
    assert not tab.sec_media.is_grid_mode()
    assert tab.grid.maximumHeight() <= CARD_SIZE.height() + 40  # hauteur ~ 1 carte
    tab.sec_media.set_grid_mode(True)  # "tout afficher" -> grille complete
    assert tab.sec_media.is_grid_mode()
    assert tab.grid.flow() == QListWidget.Flow.LeftToRight  # vraie grille : wrap en lignes
    assert tab.grid.isWrapping() is True


def test_raw_section_collapsible(app):
    tab = make_tab()
    assert tab.table.isVisibleTo(tab)
    tab.sec_raw.set_collapsed(True)
    assert not tab.table.isVisibleTo(tab)
    tab.sec_raw.set_collapsed(False)
    assert tab.table.isVisibleTo(tab)


def test_section_header_shows_title_only(app):
    """Le header affiche le titre de section seul (le compteur global reste en haut)."""
    from pitare.i18n import tr

    tab = make_tab()
    assert tab.sec_media.header.title_label.text() == tr("search.section.media")
    assert tab.sec_raw.header.title_label.text() == tr("search.section.torrents")


def test_collapse_survives_rerender(app):
    """Replier une section puis relancer une recherche conserve l'etat replie."""
    tab = make_tab()
    tab.sec_media.set_collapsed(True)
    tab._on_search(keep_local=True)
    assert wait_search(tab)
    assert tab.sec_media.is_collapsed()
    assert not tab.grid.isVisibleTo(tab)


def test_collapse_animated(app):
    """Le collapse animé met l'état à jour immédiatement et termine à body caché/visible."""
    from PySide6.QtWidgets import QWidget

    from pitare.ui.section import CollapsibleSection

    sec = CollapsibleSection("Test")
    sec.add_body(QWidget())
    sec.resize(600, 400)
    sec.show()
    QTest.qWait(30)
    sec.set_collapsed_animated(True)
    assert sec.is_collapsed()  # état immédiat
    QTest.qWait(320)  # fin de l'anim (200 ms)
    assert not sec.body.isVisibleTo(sec)
    sec.set_collapsed_animated(False)
    QTest.qWait(320)
    assert sec.body.isVisibleTo(sec)
    sec.close()


def test_skeletons_shown_during_loading(app):
    """Pendant une recherche sans résultats encore arrivés, les skeletons shimmer s'affichent."""
    tab = make_tab()
    tab.results = []
    tab.tmdb_results = []
    tab.anime_results = []
    tab._local_results = []
    tab._loading = False
    tab._render()
    assert not tab.skeletons.isVisibleTo(tab)
    tab._set_loading(True, "Recherche…")
    assert tab.skeletons.isVisibleTo(tab)  # loading et aucun résultat -> shimmer
    assert not tab.scroll.isVisibleTo(tab)
    tab._set_loading(False)
    assert not tab.skeletons.isVisibleTo(tab)
    tab.close()


def test_hover_card_backdrop_et_restauration(app):
    """Au survol d'une card (CarouselList.set_hover -> _card_icon hover=True), le backdrop
    préchargé (R14) remplace le poster + overlay/meta ; au leave, la card est restaurée."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap

    tab = make_tab()
    grid = tab.grid
    item = grid.item(0)
    assert item is not None
    key = item.data(Qt.ItemDataRole.UserRole + 1)  # clé vignette posée par _render_grid_section
    assert key
    from pitare.ui.thumbnails import CARD_SIZE
    orig_img = item.icon().pixmap(CARD_SIZE).toImage()
    bd = QPixmap(CARD_SIZE)
    bd.fill()  # noir uni : pixels différents du placeholder
    tab.loader.mem[key + ":bd"] = bd
    grid.set_hover(item)  # survol -> hover=True (backdrop + overlay + meta)
    assert item.icon().pixmap(CARD_SIZE).toImage() != orig_img
    grid.set_hover(None)  # leave -> restaure l'icône de repos (mêmes pixels)
    assert item.icon().pixmap(CARD_SIZE).toImage() == orig_img
    tab.close()


# --- filtres de la section Films & séries + bouton « Voir plus » (R2/R3) -----


def test_media_filters_type_rating_year_genre_client_side(app):
    """Les filtres Type/Note/Année/Genre de la section média s'appliquent client-side."""
    tab = make_tab()
    tab.tmdb_results = [
        make_media("Film A", "movie", rating=8.0, year=2020, genres=[{"id": 28, "name": "Action"}], tmdb_id=1),
        make_media("Serie B", "show", rating=6.0, year=2024, genres=[{"id": 18, "name": "Drame"}], tmdb_id=2),
    ]
    assert sorted(r.title for r in tab._filtered_tmdb()) == ["Film A", "Serie B"]

    tab.media_type_filter.setCurrentIndex(tab.media_type_filter.findData("movie"))  # Films
    assert [r.title for r in tab._filtered_tmdb()] == ["Film A"]
    tab.media_type_filter.setCurrentIndex(0)  # Tous

    tab.media_rating_filter.setCurrentIndex(tab.media_rating_filter.findData(7.0))  # >= 7
    assert [r.title for r in tab._filtered_tmdb()] == ["Film A"]
    tab.media_rating_filter.setCurrentIndex(0)

    tab.media_year_filter.setValue(2024)
    assert [r.title for r in tab._filtered_tmdb()] == ["Serie B"]
    tab.media_year_filter.setValue(tab.media_year_filter.minimum())  # "Toutes"

    idx = tab.media_genre_filter.findData(28)
    assert idx >= 0  # genres charges depuis /api/{movies|shows}/genres
    tab.media_genre_filter.setCurrentIndex(idx)
    assert [r.title for r in tab._filtered_tmdb()] == ["Film A"]
    tab.close()


def test_media_filter_change_does_not_retrigger_search(app):
    """Changer un filtre ne relance aucune recherche : juste un re-rendu."""
    tab = make_tab()
    tab.run_search("matrix", local=[])
    assert wait_search(tab)
    n = len(_search_calls(tab))
    tab.media_rating_filter.setCurrentIndex(2)
    tab.media_type_filter.setCurrentIndex(1)
    tab.media_year_filter.setValue(2000)
    QTest.qWait(50)
    assert len(_search_calls(tab)) == n
    tab.close()


def test_media_voir_plus_fetches_page_2_and_appends(app):
    """« Voir plus » charge la page 2 (movie + show) et l'ajoute (dedup par (type, tmdb_id))."""
    tab = make_tab()
    tab.run_search("matrix", local=[])
    assert wait_search(tab)
    assert tab._tmdb_page == 1 and tab._tmdb_has_more is True
    assert tab.media_more_btn.isVisibleTo(tab)
    before = len(tab.tmdb_results)

    tab._on_media_voir_plus()
    assert wait_search(tab)

    assert tab._tmdb_page == 2
    assert tab._tmdb_has_more is False  # total_pages == 2 -> epuise
    calls = _search_calls(tab)[-2:]
    assert {c["params"].get("type") for c in calls} == {"movie", "show"}
    assert all(int(c["params"].get("page")) == 2 for c in calls)
    assert all(int(c["params"].get("limit")) == 20 for c in calls)
    assert len(tab.tmdb_results) > before
    keys = [(r.media_type, r.extra.get("tmdb_id")) for r in tab.tmdb_results]
    assert len(keys) == len(set(keys))  # pas de doublon
    assert not tab.media_more_btn.isVisibleTo(tab)  # epuise -> bouton masque
    tab.close()


def test_media_voir_plus_hidden_when_exhausted(app):
    """total_pages == 1 : le bouton « Voir plus » reste masque."""
    payload = {"items": [
        {"type": "movie", "tmdb_id": 603, "title": "The Matrix", "year": 1999, "rating": 8.7},
    ], "page": 1, "limit": 20, "total_pages": 1, "total_results": 1}
    tab = make_tab(search_payload=payload)
    tab.run_search("matrix", local=[])
    assert wait_search(tab)
    assert tab._tmdb_page == 1 and tab._tmdb_has_more is False
    assert tab.media_more_btn.isVisibleTo(tab) is False
    tab.close()


def test_media_chips_appear_when_type_filter_set_and_reset(app):
    """Task 12 : filtre Type = Films -> 1 chip dans la barre média ; clic -> retour
    à « Tous » et chips cachés (reset client-side, via _render)."""
    from PySide6.QtWidgets import QPushButton

    tab = make_tab()
    assert tab.media_chips.isHidden()  # aucun filtre actif
    tab.media_type_filter.setCurrentIndex(tab.media_type_filter.findData("movie"))
    btns = tab.media_chips.findChildren(QPushButton, "chipSoft")
    assert len(btns) == 1
    assert btns[0].property("chipKey") == "type"
    btns[0].click()
    assert tab.media_type_filter.currentIndex() == 0
    assert tab.media_chips.findChildren(QPushButton, "chipSoft") == []
    assert tab.media_chips.isHidden()
    tab.close()


def test_stale_tmdb_more_worker_does_not_contaminate_new_search(app):
    """Régression : un worker « Voir plus » (tmdb_more) encore en vol quand une
    NOUVELLE recherche démarre ne doit jamais polluer tmdb_results ni
    _tmdb_page/_tmdb_has_more de la nouvelle recherche."""
    import threading

    gate = threading.Event()  # bloque la route page-2 de "matrix" tant qu'il est fermé

    def payload(params=None):
        params = params or {}
        page = int(params.get("page", 1) or 1)
        query = str(params.get("query", ""))
        if page <= 1:
            if query == "matrix":
                items = [{"type": "movie", "tmdb_id": 603, "title": "The Matrix", "year": 1999,
                          "rating": 8.7, "genre_ids": [28]}]
            else:
                items = [{"type": "movie", "tmdb_id": 999, "title": "Other Result", "year": 2024,
                          "rating": 7.0, "genre_ids": [28]}]
        elif query == "matrix":
            gate.wait(10)  # le worker tmdb_more reste bloqué en vol tant que le gate est fermé
            items = [{"type": "movie", "tmdb_id": 605, "title": "OLD PAGE2 ITEM", "year": 2003,
                      "rating": 6.6, "genre_ids": [28]}]
        else:
            items = [{"type": "movie", "tmdb_id": 998, "title": "Other Page2", "year": 2024,
                      "rating": 6.0, "genre_ids": [28]}]
        return {"items": items, "page": page, "limit": 20, "total_pages": 2, "total_results": 5}

    tab = make_tab(search_payload=payload)
    assert tab._tmdb_page == 1 and tab._tmdb_has_more is True

    tab._on_media_voir_plus()  # worker tmdb_more pour "matrix" page 2, bloqué par le gate
    QTest.qWait(100)
    stale = tab._workers.get("tmdb_more")
    assert stale is not None and stale.isRunning()

    tab.run_search("other", local=[])  # nouvelle recherche pendant que tmdb_more tourne
    deadline = time.monotonic() + 5.0  # attend la fin des workers de la NOUVELLE recherche
    while time.monotonic() < deadline:
        if not (set(tab._workers) & {"tmdb", "anime", "raw"}):
            break
        for w in list(tab._workers.values()):
            if w.isRunning():
                w.wait(50)
        QTest.qWait(10)
    QTest.qWait(50)
    assert [r.title for r in tab.tmdb_results] == ["Other Result"]
    assert tab._tmdb_page == 1 and tab._tmdb_has_more is True

    gate.set()  # le worker stale se termine maintenant
    stale.wait(3000)
    QTest.qWait(150)  # laisse passer les signaux queued

    titles = [r.title for r in tab.tmdb_results]
    assert not any("OLD" in t for t in titles)  # pas de contamination de l'ancienne recherche
    assert titles == ["Other Result"]  # uniquement la route "other"
    assert tab._tmdb_page == 1  # meta de la page 1 de "other" (total_pages=2)
    assert tab._tmdb_has_more is True
    tab.close()


def test_search_media_card_has_year_badge(app):
    """F5 : la recherche affiche le badge annee en haut a droite via compose_card(year=)."""
    from PySide6.QtGui import QImage

    from pitare.ui.thumbnails import CARD_SIZE

    tab = make_tab()
    item = tab.grid.item(0)  # The Matrix, extra year=1999
    assert item is not None
    img = item.icon().pixmap(CARD_SIZE).toImage().convertToFormat(QImage.Format.Format_ARGB32)
    n = 0
    for x in range(CARD_SIZE.width() - 70, CARD_SIZE.width() - 6):
        for y in range(8, 32):
            c = img.pixelColor(x, y)
            if c.alpha() == 255 and c.red() > 240 and c.green() > 240 and c.blue() > 240:
                n += 1
    assert n > 5  # badge 1999
    tab.close()
