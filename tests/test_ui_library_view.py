"""Tests offscreen de la vue Bibliothèque (sections En cours / Favoris / Suivi / Historique)."""

import os

import pytest
from PySide6.QtWidgets import QMessageBox
from PySide6.QtWidgets import QApplication

from pitare.library import Library
from pitare.ui.library_view import LibraryView

SECTION_KEYS = ("ongoing", "favorites", "tracking", "history")


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def _work(lib, key="tmdb:tv:1399", title="GoT", **kw):
    w = lib.work(key)
    w.update({"title": title, "kind": kw.pop("kind", "tv"), "tmdb_id": 1399, **kw})
    lib.save()
    return w


def test_sections_present_and_empty_state(app, tmp_path):
    view = LibraryView(Library(tmp_path / "lib.json"))
    view.show()
    assert tuple(view.sections.keys()) == SECTION_KEYS
    assert view.empty_wrap.isVisible()  # rien en bibliothèque -> état vide
    view.close()
    view.deleteLater()


def test_ongoing_card_emits_play(app, tmp_path):
    lib = Library(tmp_path / "lib.json")
    _work(lib, last_uri="magnet:e1", last_title="GoT S01E03", last_progress=0.42,
          last_season=1, last_episode=3, last_updated=100.0)
    view = LibraryView(lib)
    view.show()
    assert not view.empty_wrap.isVisible()
    grid = view.sections["ongoing"]
    assert grid.count() == 1
    received = []
    view.play_requested.connect(received.append)
    view._play_card(grid.item(0))
    assert len(received) == 1
    assert received[0].uri == "magnet:e1"
    view.close()
    view.deleteLater()


def test_ongoing_card_click_resumes(app, tmp_path):
    """Un clic sur une carte 'En cours' lance la reprise (pas la fiche)."""
    lib = Library(tmp_path / "lib.json")
    _work(lib, last_uri="magnet:e1", last_title="GoT S01E03", last_progress=0.42,
          last_season=1, last_episode=3, last_updated=100.0)
    view = LibraryView(lib)
    view.show()
    grid = view.sections["ongoing"]
    grid.setCurrentItem(grid.item(0))
    played, opened = [], []
    view.play_requested.connect(played.append)
    view.open_media.connect(opened.append)
    view._on_card_clicked(grid)
    assert len(played) == 1 and played[0].uri == "magnet:e1"
    assert not opened
    view.close()
    view.deleteLater()


def test_favorite_card_click_opens_detail(app, tmp_path):
    """Une carte sans URI (favori jamais joué) ouvre la fiche média."""
    lib = Library(tmp_path / "lib.json")
    lib.set_favorite("tmdb:movie:550", True, title="Fight Club", kind="movie", tmdb_id=550)
    view = LibraryView(lib)
    view.show()
    grid = view.sections["favorites"]
    grid.setCurrentItem(grid.item(0))
    played, opened = [], []
    view.play_requested.connect(played.append)
    view.open_media.connect(opened.append)
    view._on_card_clicked(grid)
    assert not played and len(opened) == 1
    assert opened[0]["media_key"] == "tmdb:movie:550"
    view.close()
    view.deleteLater()


def test_favorites_and_tracking_sections(app, tmp_path):
    lib = Library(tmp_path / "lib.json")
    lib.set_favorite("tmdb:movie:550", True, title="Fight Club", kind="movie", tmdb_id=550)
    lib.set_tracking("tmdb:tv:1399", True, title="GoT", kind="tv", tmdb_id=1399)
    view = LibraryView(lib)
    view.show()
    assert view.sections["favorites"].count() == 1
    assert view.sections["tracking"].count() == 1
    assert view.sections["ongoing"].count() == 0
    view.close()
    view.deleteLater()


def test_history_section_lists_recent_plays(app, tmp_path):
    lib = Library(tmp_path / "lib.json")
    lib.record_play("magnet:a", "Film A", 0.9)
    view = LibraryView(lib)
    view.show()
    assert view.sections["history"].count() == 1
    view.close()
    view.deleteLater()


def test_refresh_picks_up_new_entries(app, tmp_path):
    lib = Library(tmp_path / "lib.json")
    view = LibraryView(lib)
    view.show()
    assert view.sections["favorites"].count() == 0
    lib.set_favorite("tmdb:movie:1", True, title="X", kind="movie", tmdb_id=1)
    view.refresh()
    assert view.sections["favorites"].count() == 1
    view.close()
    view.deleteLater()


def test_next_episode_signal_from_tracking_card(app, tmp_path):
    """Le menu contextuel d'une carte suivie émet next_episode_requested avec l'œuvre."""
    lib = Library(tmp_path / "lib.json")
    lib.set_tracking("tmdb:tv:1399", True, title="GoT", kind="tv", tmdb_id=1399)
    view = LibraryView(lib)
    view._seasons_cache["tmdb:tv:1399"] = [{"season_number": 1, "episode_count": 10}]
    view.show()
    grid = view.sections["tracking"]
    grid.setCurrentItem(grid.item(0))
    received = []
    view.next_episode_requested.connect(received.append)
    view._request_next_episode(grid)
    assert len(received) == 1
    assert received[0]["media_key"] == "tmdb:tv:1399"
    view.close()
    view.deleteLater()


def test_next_episode_badge_uses_cached_seasons(app, tmp_path):
    """Avec des saisons en cache, le badge de la carte suivi indique l'épisode suivant."""
    lib = Library(tmp_path / "lib.json")
    lib.set_tracking("tmdb:tv:1399", True, title="GoT", kind="tv", tmdb_id=1399)
    lib.mark_episode_watched("tmdb:tv:1399", 1, 1)
    view = LibraryView(lib)
    view._seasons_cache["tmdb:tv:1399"] = [{"season_number": 1, "episode_count": 10}]
    view.show()
    grid = view.sections["tracking"]
    item = grid.item(0)
    w = item.data(0x0100)  # Qt.ItemDataRole.UserRole
    assert view._next_episode_of(w) == (1, 2)
    view.close()
    view.deleteLater()


def test_context_menu_remove_favorite(app, tmp_path):
    lib = Library(tmp_path / "lib.json")
    lib.set_favorite("tmdb:movie:550", True, title="Fight Club", kind="movie", tmdb_id=550)
    view = LibraryView(lib)
    view.show()
    grid = view.sections["favorites"]
    grid.setCurrentItem(grid.item(0))
    view._remove_favorite(grid)
    assert not lib.is_favorite_key("tmdb:movie:550")
    assert view.sections["favorites"].count() == 0
    view.close()
    view.deleteLater()


def test_delete_work_card_removes_everything(app, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, 'question', staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    """Supprimer une carte œuvre retire l'œuvre ET son historique, puis rafraîchit."""
    lib = Library(tmp_path / "lib.json")
    lib.record_play("magnet:e1", "GoT S01E03", 0.42, extra={
        "media_key": "tmdb:tv:1399", "season": 1, "episode": 3})
    lib.set_tracking("tmdb:tv:1399", True, title="GoT", kind="tv", tmdb_id=1399)
    view = LibraryView(lib)
    view.show()
    grid = view.sections["ongoing"]
    assert grid.count() == 1
    grid.setCurrentItem(grid.item(0))
    view._delete_card(grid)
    assert "tmdb:tv:1399" not in lib.data["works"]
    assert lib.history() == []
    assert view.sections["ongoing"].count() == 0
    assert view.empty_wrap.isVisible()  # plus rien -> état vide
    view.close()
    view.deleteLater()


def test_delete_history_card_keeps_work(app, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, 'question', staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    """Supprimer une carte de la section Historique ne supprime que l'entrée URI."""
    lib = Library(tmp_path / "lib.json")
    lib.record_play("magnet:a", "Film A", 0.9, extra={"media_key": "tmdb:movie:1"})
    lib.set_favorite("tmdb:movie:1", True, title="Film A", kind="movie", tmdb_id=1)
    view = LibraryView(lib)
    view.show()
    grid = view.sections["history"]
    assert grid.count() == 1
    grid.setCurrentItem(grid.item(0))
    view._delete_card(grid)
    assert lib.history() == []
    assert lib.is_favorite_key("tmdb:movie:1")  # l'œuvre favori reste
    assert view.sections["favorites"].count() == 1
    view.close()
    view.deleteLater()
