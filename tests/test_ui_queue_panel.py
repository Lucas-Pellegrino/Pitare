"""Tests offscreen du panneau file d'attente (liste + lire/retirer/vider)."""

import os

import pytest
from PySide6.QtWidgets import QMessageBox
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import TorrentResult


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def _items():
    return [TorrentResult(title="A", uri="magnet:?a"), TorrentResult(title="B", uri="magnet:?b")]


def test_queue_panel_lists_and_remove(app):
    from pitare.ui.queue_panel import QueuePanel

    panel = QueuePanel()
    panel.set_queue(_items())
    assert panel.list.count() == 2
    removed, changed = [], []
    panel.removed.connect(removed.append)
    panel.changed.connect(lambda: changed.append(1))
    panel.remove_at(0)
    assert panel.list.count() == 1
    assert panel.list.item(0).text() == "B"
    assert removed == [0] and changed == [1]
    panel.deleteLater()


def test_queue_panel_play_at_and_clear(app, monkeypatch):
    monkeypatch.setattr(QMessageBox, 'question', staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    from pitare.ui.queue_panel import QueuePanel

    panel = QueuePanel()
    panel.set_queue(_items())
    played = []
    panel.play_at.connect(played.append)
    panel.list.setCurrentRow(1)
    panel._on_play()
    assert played == [1]
    cleared = []
    panel.cleared.connect(lambda: cleared.append(1))
    panel.clear()
    assert panel.list.count() == 0 and cleared == [1]
    panel.deleteLater()
