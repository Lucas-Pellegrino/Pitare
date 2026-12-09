"""Tests offscreen de la vue Historique (onglets Reprendre / Favoris / Vus)."""

import os

import pytest
from PySide6.QtWidgets import QApplication

from pitare.library import Library
from pitare.ui.history_view import HistoryView


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def _row_meta(lst, row=0):
    item = lst.item(row)
    widget = lst.itemWidget(item)
    return widget.meta_label.text()


def test_resume_tab_label_with_duration(app, tmp_path):
    lib = Library(tmp_path / "lib.json")
    lib.record_play("magnet:?x=1", "Film A", 0.25, extra={"duration": 3600.0})
    view = HistoryView(lib)
    view.show()
    assert view.tabs.count() == 3
    meta = _row_meta(view.lists["resume"])
    assert "15:00" in meta
    assert "1:00:00" in meta
    view.close()
    view.deleteLater()


def test_percent_fallback_without_duration(app, tmp_path):
    lib = Library(tmp_path / "lib.json")
    lib.record_play("magnet:?x=2", "Film B", 0.42)
    view = HistoryView(lib)
    view.show()
    assert _row_meta(view.lists["resume"]) == "42%"
    view.close()
    view.deleteLater()


def test_favorites_and_watched_tabs(app, tmp_path):
    lib = Library(tmp_path / "lib.json")
    lib.record_play("magnet:?fav", "Film Fav", 0.1)
    lib.add_favorite("magnet:?fav", "Film Fav")
    lib.record_play("magnet:?vu", "Film Vu", 1.0)
    lib.mark_watched("magnet:?vu")
    view = HistoryView(lib)
    view.show()
    assert view.lists["resume"].count() == 1  # seul le non-vu
    assert view.lists["favorites"].count() == 1
    assert view.lists["watched"].count() == 1
    # action contextuelle de l'onglet favoris = retirer des favoris
    view.tabs.setCurrentIndex(1)
    view.lists["favorites"].setCurrentRow(0)
    view._on_action()
    assert not lib.is_favorite("magnet:?fav")
    assert view.lists["favorites"].count() == 0
    view.close()
    view.deleteLater()


def test_ui_resume_excludes_zero_progress(app, tmp_path):
    """Une lecture jamais commencée (0%) n'apparaît pas dans Reprendre."""
    lib = Library(tmp_path / "lib.json")
    lib.record_play("magnet:?x=0", "Film Zero", 0.0)
    lib.record_play("magnet:?x=1", "Film Un", 0.5)
    view = HistoryView(lib)
    view.show()
    assert view.lists["resume"].count() == 1
    item = view.lists["resume"].item(0)
    assert item.data(256)["uri"] == "magnet:?x=1"  # Qt.ItemDataRole.UserRole
    view.close()
    view.deleteLater()


def test_ui_history_dedups_by_normalized_title(app, tmp_path):
    """Deux uris avec le meme titre (ex. .mkv vs sans extension) n'apparaissent qu'une fois."""
    lib = Library(tmp_path / "lib.json")
    lib.record_play("magnet:?a", "The.Boulet.Brothers.2021.mkv", 0.2)
    lib.record_play("magnet:?b", "The Boulet Brothers 2021", 0.8)
    # timestamps explicites : time.time() peut renvoyer la meme valeur aux deux appels
    lib.data["history"]["magnet:?a"]["updated"] = 1.0
    lib.data["history"]["magnet:?b"]["updated"] = 2.0  # plus recent -> garde
    view = HistoryView(lib)
    view.show()
    assert view.lists["resume"].count() == 1
    item = view.lists["resume"].item(0)
    assert item.data(256)["uri"] == "magnet:?b"
    view.close()
    view.deleteLater()
