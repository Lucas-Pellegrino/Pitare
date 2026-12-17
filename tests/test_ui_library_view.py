"""Tests offscreen de la vue Bibliothèque v2 (sections carrousel : En cours /
Ma bibliothèque (daemon) / Vus / Torrents / Historique groupé, filtre, tri, menus)."""

import os

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox, QApplication

from pitare.daemon.client import TorrentResult
from pitare.daemon.library_cache import DaemonLibraryCache
from pitare.library import Library
from pitare.ui.library_view import LibraryView, SECTION_KEYS

EXPECTED_SECTIONS = ("ongoing", "library", "watched", "torrents", "history")


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


class FakeClient:
    """Client factice : show() renvoie des saisons bidons, library_list une biblio bidon."""

    def __init__(self, seasons=None, library=None):
        self._seasons = seasons if seasons is not None else [{"season_number": 1, "episode_count": 3}]
        # library : {"movies": [(tmdb_id, title)...], "shows": [...]}
        self._library = library if library is not None else {"movies": [], "shows": []}
        self.removed = []

    def show(self, tmdb_id, lang=None):
        return {"seasons": self._seasons}

    def library_list(self, kind, page=1):
        if page > 1:
            return []
        return [
            TorrentResult(uri="", title=title,
                          media_type="movie" if kind == "movies" else "show",
                          extra={"tmdb_id": tid})
            for tid, title in self._library.get(kind, [])
        ]

    def library_remove(self, kind, tmdb_id):
        self.removed.append((kind, int(tmdb_id)))
        self._library[kind] = [(t, n) for t, n in self._library.get(kind, []) if t != int(tmdb_id)]


class OfflineClient(FakeClient):
    """Daemon éteint : toute requête lève une exception."""

    def library_list(self, kind, page=1):
        raise ConnectionError("daemon éteint")


def _lib(tmp_path) -> Library:
    return Library(tmp_path / "lib.json")


def _cache(tmp_path) -> DaemonLibraryCache:
    return DaemonLibraryCache(tmp_path / "lib_daemon.json")


def _work(lib, key="tmdb:tv:1399", title="GoT", **kw):
    w = lib.work(key)
    w.update({"title": title, "kind": kw.pop("kind", "tv"), "tmdb_id": 1399, **kw})
    lib.save()
    return w


# --- structure ---------------------------------------------------------------


def test_sections_present_and_empty_state(app, tmp_path):
    view = LibraryView(_lib(tmp_path), lib_cache=_cache(tmp_path))
    view.show()
    assert tuple(view.sections.keys()) == EXPECTED_SECTIONS
    assert all(hasattr(view._section_blocks[k], "set_collapsed") for k in EXPECTED_SECTIONS)
    assert view.empty_wrap.isVisibleTo(view)  # biblio vide -> état vide
    view.close()


def test_sections_are_collapsible_and_carousel(app, tmp_path):
    from PySide6.QtWidgets import QListWidget

    lib = _lib(tmp_path)
    cache = _cache(tmp_path)
    client = FakeClient(library={"movies": [(1, "Film")], "shows": []})
    view = LibraryView(lib, client, lib_cache=cache)
    view.resize(1200, 800)
    view.show()
    grid = view.sections["library"]
    assert grid.count() == 1
    assert grid.flow() == QListWidget.Flow.LeftToRight  # carrousel par défaut
    sec = view._section_blocks["library"]
    sec.set_collapsed(True)
    assert sec.is_collapsed() and not grid.isVisibleTo(view)
    sec.set_collapsed(False)
    assert grid.isVisibleTo(view)
    # mode grille via le bouton
    sec.set_grid_mode(True)
    assert grid.flow() == QListWidget.Flow.LeftToRight  # vraie grille : wrap en lignes
    assert grid.isWrapping() is True
    view.close()


# --- section Ma bibliothèque (daemon) ----------------------------------------


def test_library_section_from_daemon(app, tmp_path):
    """La section « Ma bibliothèque » est alimentée par library_list (daemon)."""
    lib = _lib(tmp_path)
    cache = _cache(tmp_path)
    client = FakeClient(library={"movies": [(1, "Alpha"), (2, "Beta")],
                                 "shows": [(1399, "GoT")]})
    view = LibraryView(lib, client, lib_cache=cache)
    view.show()
    assert view.sections["library"].count() == 3
    assert cache.is_in("movies", 1) and cache.is_in("shows", 1399)  # cache synchronisé
    assert cache.fetched_at > 0
    view.close()


def test_library_section_offline_falls_back_to_cache(app, tmp_path):
    """Daemon éteint : repli sur le cache local read-only (cartes minimales par tmdb_id)."""
    lib = _lib(tmp_path)
    cache = _cache(tmp_path)
    cache.set("movies", 550, True)
    view = LibraryView(lib, OfflineClient(), lib_cache=cache)
    view.show()
    assert view.sections["library"].count() == 1
    w = view.sections["library"].item(0).data(256)
    assert w["work_key"] == "tmdb:movie:550" and w["tmdb_id"] == 550
    view.close()


def test_search_filter_and_sort_on_library_section(app, tmp_path):
    lib = _lib(tmp_path)
    client = FakeClient(library={"movies": [(1, "Alpha"), (2, "Beta")], "shows": []})
    view = LibraryView(lib, client, lib_cache=_cache(tmp_path))
    view.show()
    assert view.sections["library"].count() == 2
    view.search_edit.setText("alp")
    assert view.sections["library"].count() == 1
    view.search_edit.setText("")
    assert view.sections["library"].count() == 2
    view.sort_box.setCurrentIndex(1)  # titre
    assert view.sections["library"].item(0).data(256).get("title") == "Alpha"
    view.close()


def test_summary_counts(app, tmp_path):
    """Le compteur « (n) » de chaque section vit dans le libellé de son chip d'onglet."""
    from PySide6.QtWidgets import QPushButton
    from pitare.i18n import tr

    lib = _lib(tmp_path)
    client = FakeClient(library={"movies": [(1, "Film")], "shows": []})
    view = LibraryView(lib, client, lib_cache=_cache(tmp_path))
    view.refresh()
    labels = [b.text() for b in view.findChildren(QPushButton, "chipSoft")]
    assert f"{tr('library.section.library')} (1)" in labels
    view.close()


# --- contenu local (inchangé) -------------------------------------------------


def test_history_grouped_by_work(app, tmp_path):
    """Deux lectures (2 URIs) de la même œuvre = UNE carte dans Historique."""
    lib = _lib(tmp_path)
    lib.record_play("magnet:a", "Film", 0.5, extra={"work_key": "tmdb:movie:1"})
    lib.record_play("magnet:b", "Film", 0.7, extra={"work_key": "tmdb:movie:1"})
    view = LibraryView(lib, lib_cache=_cache(tmp_path))
    view.refresh()
    assert view.sections["history"].count() == 1
    assert view.sections["ongoing"].count() == 1  # aussi dans En cours
    view.close()


def test_history_entry_keeps_show_identity_and_episode_metadata(app, tmp_path):
    """Une carte Historique de série conserve l'identité de l'œuvre (kind/tmdb_id/poster)
    et l'épisode, pour rouvrir la bonne branche (saisons) depuis la fiche."""
    lib = _lib(tmp_path)
    lib.record_play(
        "magnet:episode", "GoT S01E02", 0.4,
        extra={
            "work_key": "tmdb:tv:42", "kind": "tv", "tmdb_id": 42,
            "poster": "poster.jpg", "overview": "Résumé",
            "season": 1, "episode": 2,
        },
    )
    view = LibraryView(lib, lib_cache=_cache(tmp_path))
    entry = view._entries()["history"][0]
    assert entry["kind"] == "tv"
    assert entry["tmdb_id"] == 42
    assert entry["poster"] == "poster.jpg"
    assert entry["last_season"] == 1
    assert entry["last_episode"] == 2
    view.close()


def test_torrents_section_holds_local_works(app, tmp_path):
    lib = _lib(tmp_path)
    lib.record_play("magnet:r", "Torrent brut", 0.5)  # work_key local:...
    view = LibraryView(lib, lib_cache=_cache(tmp_path))
    view.refresh()
    assert view.sections["torrents"].count() == 1
    assert view.sections["ongoing"].count() == 1
    view.close()


def test_watched_section(app, tmp_path):
    lib = _lib(tmp_path)
    lib.record_play("magnet:f", "Film vu", 0.99)  # local:... à 99% -> vu
    view = LibraryView(lib, lib_cache=_cache(tmp_path))
    view.refresh()
    assert view.sections["watched"].count() == 1
    view.close()


# --- clics -------------------------------------------------------------------


def test_ongoing_card_click_emits_play(app, tmp_path):
    """Un torrent brut local (sans identité d'œuvre) se lance directement au clic."""
    lib = _lib(tmp_path)
    lib.record_play("magnet:a", "Torrent brut", 0.5)  # work_key local:magnet:a
    view = LibraryView(lib, lib_cache=_cache(tmp_path))
    view.show()
    received = []
    view.play_requested.connect(received.append)
    grid = view.sections["ongoing"]
    grid.setCurrentRow(0)
    view._on_card_clicked(grid)
    assert len(received) == 1 and received[0].uri == "magnet:a"
    view.close()


def test_identified_history_card_opens_detail(app, tmp_path):
    """Une carte Historique rattachée à une œuvre (tmdb_id) ouvre la fiche,
    pas la lecture directe."""
    lib = _lib(tmp_path)
    lib.record_play(
        "magnet:show", "GoT S01E01", 0.4,
        extra={"work_key": "tmdb:tv:42", "kind": "tv", "tmdb_id": 42},
    )
    view = LibraryView(lib, lib_cache=_cache(tmp_path))
    opened, played = [], []
    view.open_media.connect(opened.append)
    view.play_requested.connect(played.append)
    grid = view.sections["history"]
    grid.setCurrentRow(0)
    view._on_card_clicked(grid)
    assert len(opened) == 1 and opened[0]["tmdb_id"] == 42
    assert played == []
    view.close()


def test_library_card_opens_detail(app, tmp_path):
    """Une carte de « Ma bibliothèque » (daemon) ouvre la fiche de l'œuvre."""
    lib = _lib(tmp_path)
    client = FakeClient(library={"movies": [(550, "Fight Club")], "shows": []})
    view = LibraryView(lib, client, lib_cache=_cache(tmp_path))
    view.show()
    opened = []
    view.open_media.connect(opened.append)
    grid = view.sections["library"]
    grid.setCurrentRow(0)
    view._on_card_clicked(grid)
    assert len(opened) == 1 and opened[0]["work_key"] == "tmdb:movie:550"
    view.close()


def test_double_click_single_emission(app, tmp_path):
    """Double-clic sur une carte = 1 seule émission (debounce)."""
    lib = _lib(tmp_path)
    lib.record_play("magnet:a", "Torrent brut", 0.5)  # work_key local: -> lecture directe
    view = LibraryView(lib, lib_cache=_cache(tmp_path))
    received = []
    view.play_requested.connect(received.append)
    grid = view.sections["ongoing"]
    grid.setCurrentRow(0)
    view._on_card_clicked(grid)
    view._on_card_clicked(grid)
    assert len(received) == 1
    view.close()


# --- menus contextuels --------------------------------------------------------


def test_context_actions_next_episode_without_cache(app, tmp_path):
    """L'action 'épisode suivant' apparaît dès que le work a un tmdb_id (plus de cache externe)."""
    from pitare.i18n import tr

    lib = _lib(tmp_path)
    _work(lib, "tmdb:tv:1399", "GoT")
    client = FakeClient(library={"movies": [], "shows": [(1399, "GoT")]})
    view = LibraryView(lib, client, lib_cache=_cache(tmp_path))
    view.show()
    grid = view.sections["library"]
    grid.setCurrentRow(0)
    names = [a[0] for a in view._context_actions_for(grid)]
    assert "next_episode" in names
    assert tr("library.ctx.next_episode")
    view.close()


def test_next_episode_emits_with_seasons(app, tmp_path):
    lib = _lib(tmp_path)
    _work(lib, "tmdb:tv:1399", "GoT")
    lib.mark_episode_watched("tmdb:tv:1399", 1, 1)
    client = FakeClient(seasons=[{"season_number": 1, "episode_count": 3}],
                        library={"movies": [], "shows": [(1399, "GoT")]})
    view = LibraryView(lib, client, lib_cache=_cache(tmp_path))
    view.show()
    received = []
    view.next_episode_requested.connect(received.append)
    grid = view.sections["library"]
    grid.setCurrentRow(0)
    w = view._current_work(grid)
    view._request_next_episode(w)
    # attendre le worker saisons
    deadline = __import__("time").monotonic() + 5
    while not received and __import__("time").monotonic() < deadline:
        QTest.qWait(50)
    assert received and received[0]["work_key"] == "tmdb:tv:1399"
    assert received[0].get("seasons") == [{"season_number": 1, "episode_count": 3}]
    view.close()


def test_mark_watched_toggle_film(app, tmp_path):
    lib = _lib(tmp_path)
    lib.record_play("magnet:f", "Film", 0.5, extra={"work_key": "tmdb:movie:9", "kind": "movie"})
    view = LibraryView(lib, lib_cache=_cache(tmp_path))
    view.show()
    grid = view.sections["ongoing"]
    grid.setCurrentRow(0)
    w = view._current_work(grid)
    assert not lib.work_watched(w["work_key"])
    view._toggle_watched(w, True)
    assert lib.work_watched(w["work_key"]) is True
    assert view.sections["watched"].count() == 1
    view._toggle_watched(w, False)
    assert lib.work_watched(w["work_key"]) is False
    view.close()


def test_context_actions_remove_from_library(app, tmp_path):
    """Menu contextuel : une seule action bibliothèque (retirer du daemon), plus de fav/suivi."""
    lib = _lib(tmp_path)
    cache = _cache(tmp_path)
    cache.set("movies", 1, True)
    client = FakeClient(library={"movies": [(1, "Film")], "shows": []})
    view = LibraryView(lib, client, lib_cache=cache)
    view.show()
    grid = view.sections["library"]
    grid.setCurrentRow(0)
    names = [a[0] for a in view._context_actions_for(grid)]
    assert "remove_from_library" in names
    assert not {"add_fav", "remove_fav", "track", "untrack"} & set(names)
    assert "mark_watched" in names and "delete" in names
    # l'action appelle DELETE daemon + met à jour le cache
    w = view._current_work(grid)
    view._remove_from_daemon_library(w)
    assert ("movies", 1) in client.removed
    assert not cache.is_in("movies", 1)
    assert view.sections["library"].count() == 0
    view.close()


def test_remove_from_library_without_client_is_noop(app, tmp_path):
    """Sans client (daemon éteint) : pas d'action de retrait proposée, aucun crash."""
    lib = _lib(tmp_path)
    cache = _cache(tmp_path)
    cache.set("movies", 1, True)
    view = LibraryView(lib, None, lib_cache=cache)
    view.show()
    grid = view.sections["library"]
    grid.setCurrentRow(0)
    names = [a[0] for a in view._context_actions_for(grid)]
    assert "remove_from_library" not in names
    view.close()


def test_delete_work_with_confirmation(app, tmp_path, monkeypatch):
    lib = _lib(tmp_path)
    lib.record_play("magnet:a", "Film A", 0.5, extra={"work_key": "tmdb:movie:1"})
    view = LibraryView(lib, lib_cache=_cache(tmp_path))
    view.show()
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    grid = view.sections["ongoing"]
    grid.setCurrentRow(0)
    view._delete_card(grid)
    assert lib.data["works"] == {} and lib.data["history"] == {}
    view.close()


def test_clear_all_with_confirmation(app, tmp_path, monkeypatch):
    lib = _lib(tmp_path)
    lib.record_play("magnet:a", "Film A", 0.5, extra={"work_key": "tmdb:movie:1"})
    view = LibraryView(lib, lib_cache=_cache(tmp_path))
    view.show()
    assert view.clear_btn.isVisibleTo(view)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    view._clear_all()
    assert lib.data["works"] == {} and lib.data["history"] == {}
    assert not view.clear_btn.isVisibleTo(view)
    view.close()


def test_refresh_picks_up_new_entries(app, tmp_path):
    lib = _lib(tmp_path)
    client = FakeClient(library={"movies": [], "shows": []})
    cache = _cache(tmp_path)
    view = LibraryView(lib, client, lib_cache=cache)
    view.show()
    assert view.empty_wrap.isVisibleTo(view)
    client._library["movies"].append((1, "Film"))
    view.refresh()
    assert view.sections["library"].count() == 1
    assert not view.empty_wrap.isVisibleTo(view)
    view.close()


def test_refresh_clears_stale_thumb_items(app, tmp_path):
    """Constat #6 : refresh() vide _thumb_items — les items Qt supprimés par
    grid.clear() ne restent pas référencés (mémoire + RuntimeError au rethème)."""
    lib = _lib(tmp_path)
    client = FakeClient(library={"movies": [(1, "Film")], "shows": []})
    view = LibraryView(lib, client, lib_cache=_cache(tmp_path))
    view.show()
    view.refresh()
    assert sum(len(v) for v in view._thumb_items.values()) == 1
    client._library["movies"].append((2, "Film 2"))
    view.refresh()
    n = sum(len(v) for v in view._thumb_items.values())
    assert n == 2, f"{n} items référencés après 2 refresh (items fantômes)"
    view.set_theme("dark")  # rethème : ne touche que les items courants, pas de RuntimeError
    view.close()


def test_library_tabs_are_chipsoft_exclusive(app, tmp_path):
    """N6 : les onglets de la barre d'outils sont des chips soft (QPushButton#chipSoft)
    checkables et exclusifs, avec le compteur « (n) » dans le libellé ; le clic
    n'affiche que la section cliquée."""
    from PySide6.QtWidgets import QPushButton

    lib = _lib(tmp_path)
    lib.record_play("magnet:a", "Film A", 0.5)  # local:magnet:a -> En cours + Torrents bruts + Historique
    client = FakeClient(library={"movies": [(1, "Film")], "shows": []})  # + Ma bibliothèque
    view = LibraryView(lib, client, lib_cache=_cache(tmp_path))
    view.show()
    tabs = view.findChildren(QPushButton, "chipSoft")
    assert len(tabs) == 4  # En cours / Ma bibliothèque / Torrents bruts / Historique
    assert all(t.isCheckable() for t in tabs)
    assert "(" in tabs[0].text()  # le compteur (n) reste dans le label du chip
    assert {t.property("sectionKey") for t in tabs} == {"ongoing", "library", "torrents", "history"}
    clicked = tabs[1]  # Ma bibliothèque
    clicked.click()
    assert clicked.isChecked()
    assert not any(t.isChecked() for t in tabs if t is not clicked)  # exclusif
    # le clic change la section affichée : seule la section cliquée reste visible
    key = clicked.property("sectionKey")
    assert view._section_blocks[key].isVisibleTo(view)
    assert not any(view._section_blocks[k].isVisibleTo(view) for k in view.sections if k != key)
    view.close()


def test_grid_mode_uses_dynamic_cards(app, tmp_path):
    """Mode grille (2026-12-13) : cards dynamiques pleine largeur ; carrousel = taille fixe CARD_SIZE."""
    from pitare.ui.thumbnails import CARD_SIZE

    lib = _lib(tmp_path)
    client = FakeClient(library={"movies": [(1, "Film")], "shows": []})
    view = LibraryView(lib, client, lib_cache=_cache(tmp_path))
    view.resize(1400, 800)
    view.show()
    QTest.qWait(50)
    grid = view.sections["library"]
    assert grid.card_size() == CARD_SIZE  # carrousel par défaut : taille fixe
    sec = view._section_blocks["library"]
    sec.set_grid_mode(True)
    QTest.qWait(50)
    app.processEvents()
    assert grid.isWrapping() is True
    assert grid.card_size() == grid.iconSize()
    assert grid.card_size().width() > 200  # pleine largeur
    assert grid.item(0).sizeHint().width() == grid.card_size().width() + 4
    sec.set_grid_mode(False)
    QTest.qWait(50)
    assert grid.card_size() == CARD_SIZE  # retour carrousel : taille fixe
    view.close()
