"""Tests offscreen de la vue Historique : libelle 'Reprendre a MM:SS' avec duree connue."""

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


def _row_meta(view, row=0):
    item = view.list.item(row)
    widget = view.list.itemWidget(item)
    return widget.meta_label.text()


def test_resume_label_with_duration(app, tmp_path):
    lib = Library(tmp_path / "lib.json")
    lib.record_play("magnet:?x=1", "Film A", 0.25, extra={"duration": 3600.0})
    view = HistoryView(lib)
    view.show()
    view.refresh()
    meta = _row_meta(view)
    assert "15:00" in meta
    assert "1:00:00" in meta
    view.close()
    view.deleteLater()


def test_percent_fallback_without_duration(app, tmp_path):
    lib = Library(tmp_path / "lib.json")
    lib.record_play("magnet:?x=2", "Film B", 0.42)
    view = HistoryView(lib)
    view.show()
    view.refresh()
    assert _row_meta(view) == "42%"
    view.close()
    view.deleteLater()
