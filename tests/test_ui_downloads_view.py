"""Tests offscreen de la vue Telechargements (ETA lisible, actions contextuelles)."""

import os

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import ElementumClient
from pitare.ui.downloads_view import DownloadsView, format_eta


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


class FakeSession:
    def __init__(self, routes):
        self.routes = routes

    def request(self, method, url, params=None, json=None, timeout=None, stream=False):
        routes = self.routes

        class Resp:
            status_code = 200

            def json(self):
                for suffix, payload in routes:
                    if url.endswith(suffix):
                        return payload
                raise AssertionError(f"route inconnue: {url}")

        return Resp()


def test_format_eta():
    assert format_eta(0) == "-"
    assert format_eta(-5) == "-"
    assert format_eta(45) == "45s"
    assert format_eta(125) == "2min05s"
    assert format_eta(3600) == "1h00"
    assert format_eta(3725) == "1h02"


def test_actions_disabled_without_selection(app):
    client = ElementumClient(session=FakeSession([("/api/torrents", {"torrents": []})]))
    view = DownloadsView(client)
    view.refresh()
    assert wait_poll(view)
    QTest.qWait(20)
    assert not view.pause_btn.isEnabled()
    assert not view.resume_btn.isEnabled()
    assert not view.delete_btn.isEnabled()
    assert view.empty_label.isVisibleTo(view)


def test_poll_preserves_selected_torrent_by_info_hash(app):
    """Un poll ne doit pas perdre la sélection courante (identifiée par info_hash,
    pas par numéro de ligne qui change quand la liste est réordonnée)."""
    client = ElementumClient(session=FakeSession([("/api/torrents", {"torrents": []})]))
    view = DownloadsView(client)
    first = {
        "name": "A", "info_hash": "a" * 40, "progress": 0.4,
        "download_rate": 1024, "upload_rate": 0, "size_bytes": 1000,
        "state": "downloading",
    }
    second = {
        "name": "B", "info_hash": "b" * 40, "progress": 0.2,
        "download_rate": 1024, "upload_rate": 0, "size_bytes": 1000,
        "state": "downloading",
    }
    view._on_status_done({"torrents": [first, second]})
    view.table.setCurrentCell(1, 0)
    assert view.delete_btn.isEnabled()
    # le second poll réordonne la liste : la sélection doit suivre l'info_hash
    view._on_status_done({"torrents": [dict(second, progress=0.3), dict(first, progress=0.5)]})
    assert view.table.currentRow() == 0
    assert view.table.item(view.table.currentRow(), 0).data(256) == "b" * 40
    assert view.delete_btn.isEnabled()
    view.deleteLater()


def test_actions_enabled_with_selection_and_eta_formatted(app):
    client = ElementumClient(session=FakeSession([("/api/torrents", {"torrents": [{
        "name": "Big.Buck.Bunny.1080p", "info_hash": "a" * 40, "progress": 0.5,
        "download_rate": 1024 * 1024, "upload_rate": 0, "size_bytes": 2_000_000_000, "state": "downloading",
    }]})]))
    view = DownloadsView(client)
    view.refresh()
    assert wait_poll(view)
    QTest.qWait(20)
    assert view.table.rowCount() == 1
    assert view.table.item(0, 4).text() == "15min53s"  # 1e9 octets restants / 1 Mo/s
    view.table.setCurrentCell(0, 0)
    QTest.qWait(20)
    assert view.pause_btn.isEnabled()
    assert view.delete_btn.isEnabled()


def _one_torrent_view(app, state="downloading", progress=0.42):
    from pitare.daemon.client import ElementumClient
    client = ElementumClient(session=FakeSession([("/api/torrents", {"torrents": [{
        "name": "Big.Buck.Bunny.1080p", "info_hash": "a" * 40, "progress": progress,
        "download_rate": 1024 * 1024, "upload_rate": 0, "size_bytes": 2_000_000_000, "state": state,
    }]})]))
    view = DownloadsView(client)
    view.refresh()
    assert wait_poll(view)
    return view


def test_progress_column_has_bar(app):
    """A7 : la colonne Progression affiche une QProgressBar, pas juste un texte."""
    from PySide6.QtWidgets import QProgressBar

    view = _one_torrent_view(app, progress=0.42)
    cell = view.table.cellWidget(0, 1)
    bar = cell.findChild(QProgressBar) if cell is not None else None
    assert bar is not None
    assert bar.value() == 42
    view.deleteLater()


def test_progress_cell_has_thick_bar_and_percent(app):
    """F10 : cellule progression = QWidget avec barre epaisse (texte interne off) + label '%' a droite."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel, QProgressBar, QWidget

    view = _one_torrent_view(app, progress=0.42)
    view.show()
    QTest.qWait(30)
    cell = view.table.cellWidget(0, 1)
    assert isinstance(cell, QWidget) and not isinstance(cell, QProgressBar)
    bar = cell.findChild(QProgressBar)
    assert bar is not None
    assert bar.value() == 42
    assert not bar.isTextVisible()
    assert bar.minimumHeight() >= 8 and bar.height() >= 8
    lbl = cell.findChild(QLabel)
    assert lbl is not None
    assert lbl.text() == "42%"
    assert lbl.alignment() & Qt.AlignmentFlag.AlignRight
    view.deleteLater()


def test_state_translated(app):
    """A8 : l'état 'downloading' est traduit, plus d'anglais brut."""
    view = _one_torrent_view(app, state="downloading")
    assert view.table.item(0, 5).text() == "Téléchargement"
    view.deleteLater()
    view = _one_torrent_view(app, state="seeding")
    assert view.table.item(0, 5).text() == "Seeds"
    view.deleteLater()


def wait_poll(view, attr="_poll_worker", timeout=5.0):
    """Attend la fin d'un PollWorker et delivre son signal done (qWait pompe les events)."""
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        w = getattr(view, attr, None)
        if w is not None and w.isRunning():
            w.wait(100)
        QTest.qWait(20)
        if getattr(view, attr, None) is None:
            return True
    return getattr(view, attr, None) is None


def test_progress_bar_and_label_share_rounded_pct(app):
    """u14 : barre et label % utilisent le même arrondi (round(prog*100)) : 0.429 -> 43 et "43%"."""
    from PySide6.QtWidgets import QLabel, QProgressBar

    view = _one_torrent_view(app, progress=0.429)
    cell = view.table.cellWidget(0, 1)
    bar = cell.findChild(QProgressBar) if cell is not None else None
    lbl = cell.findChild(QLabel) if cell is not None else None
    assert bar is not None and lbl is not None
    assert bar.value() == 43
    assert lbl.text() == f"{bar.value()}%"
    view.deleteLater()


def test_progress_header_not_truncated(app):
    """N3 : l'en-tête « Progression » tient entier dans sa colonne (plus de "'ROGRESSION" tronqué),
    et la cellule progression (barre 8px + label %) tient aussi dans la colonne."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel

    from pitare.i18n import tr
    from pitare.ui.downloads_view import HEADER_KEYS

    view = _one_torrent_view(app)
    view.show()
    QTest.qWait(50)
    header = view.table.horizontalHeader()
    progress_text = tr("downloads.col.progress")
    col = next(
        i for i, key in enumerate(HEADER_KEYS)
        if (header.model().headerData(i, Qt.Orientation.Horizontal) or "") == progress_text
    )
    item = view.table.horizontalHeaderItem(col)
    assert item is not None and item.text() == progress_text
    fm = header.fontMetrics()
    header_need = fm.horizontalAdvance(item.text()) + 24  # marge padding + indicateur de tri
    assert header.sectionSize(col) >= header_need, (
        f"header tronqué: sectionSize({col})={header.sectionSize(col)} < {header_need}"
    )
    cell = view.table.cellWidget(0, col)
    assert cell is not None
    lbl = cell.findChild(QLabel)
    assert lbl is not None and lbl.minimumWidth() > 0
    cell_need = cell.minimumSizeHint().width()
    assert header.sectionSize(col) >= cell_need, (
        f"cellule progression comprimée: sectionSize({col})={header.sectionSize(col)} < {cell_need}"
    )
    view.deleteLater()



# --- Lecture en cours (has_player) : état, actions, panneau détail, file d'attente ---

PLAYING_TORRENT = {
    "name": "Movie 2021", "info_hash": "c" * 40, "has_player": True,
    "progress": 0.4, "download_rate": 2048, "upload_rate": 512,
    "size_bytes": 2000, "state": "downloading", "peers": 12, "seeds": 54,
}
PLAIN_TORRENT = {
    "name": "Other", "info_hash": "d" * 40, "has_player": False,
    "progress": 0.2, "download_rate": 1024, "upload_rate": 0,
    "size_bytes": 1000, "state": "downloading",
}


def _view_with_torrents(app, torrents):
    client = ElementumClient(session=FakeSession([("/api/torrents", {"torrents": torrents})]))
    view = DownloadsView(client)
    view._on_status_done({"torrents": torrents})
    return view


def test_playing_torrent_gets_playing_state_label(app):
    from pitare.i18n import tr
    view = _view_with_torrents(app, [PLAYING_TORRENT, PLAIN_TORRENT])
    playing_text = view.table.item(0, 5).text()
    plain_text = view.table.item(1, 5).text()
    assert playing_text == tr("downloads.state.playing")
    assert playing_text != plain_text
    view.deleteLater()


def test_playback_actions_only_on_playing_row(app):
    view = _view_with_torrents(app, [PLAYING_TORRENT, PLAIN_TORRENT])
    view.table.setCurrentCell(0, 0)  # ligne has_player
    assert view.reopen_btn.isEnabled() and view.kill_btn.isEnabled() and view.stop_btn.isEnabled()
    view.table.setCurrentCell(1, 0)  # ligne sans lecteur
    assert not view.reopen_btn.isEnabled() and not view.kill_btn.isEnabled() and not view.stop_btn.isEnabled()
    view.deleteLater()


def test_playback_actions_emit_signals_with_info_hash(app):
    view = _view_with_torrents(app, [PLAYING_TORRENT])
    view.table.setCurrentCell(0, 0)
    got = {}
    view.reopen_playback.connect(lambda h: got.setdefault("reopen", h))
    view.kill_player.connect(lambda h: got.setdefault("kill", h))
    view.stop_playback.connect(lambda h: got.setdefault("stop", h))
    view.reopen_btn.click()
    view.kill_btn.click()
    view.stop_btn.click()
    assert got == {"reopen": "c" * 40, "kill": "c" * 40, "stop": "c" * 40}
    view.deleteLater()


def test_detail_panel_filled_by_update_playback_detail(app):
    view = _view_with_torrents(app, [PLAYING_TORRENT])
    view.table.setCurrentCell(0, 0)
    session = {"buffer_progress": 42.5, "download_rate": 3 * 1024 * 1024, "peers": 12, "seeds": 54, "state": "ready"}
    view.update_playback_detail(session, pos=125.0, dur=250.0, sub_state="FR")
    assert view.detail_panel.isVisibleTo(view)
    assert "2:05" in view.detail_pos_label.text() and "4:10" in view.detail_pos_label.text()
    assert "42" in view.detail_buffer_label.text()
    assert "12" in view.detail_peers_label.text() and "54" in view.detail_peers_label.text()
    assert "FR" in view.detail_sub_label.text()
    view.deleteLater()


def test_detail_panel_hidden_without_playing_selection(app):
    view = _view_with_torrents(app, [PLAIN_TORRENT])
    view.table.setCurrentCell(0, 0)
    view.update_playback_detail({}, pos=0, dur=0, sub_state="")
    assert not view.detail_panel.isVisibleTo(view)
    view.deleteLater()


def test_pick_subtitles_button_emits_info_hash(app):
    view = _view_with_torrents(app, [PLAYING_TORRENT])
    view.table.setCurrentCell(0, 0)
    got = []
    view.pick_subtitles.connect(got.append)
    view.pick_subtitles_btn.click()
    assert got == ["c" * 40]
    view.deleteLater()


def test_queue_panel_integrated_in_view(app):
    from pitare.ui.queue_panel import QueuePanel
    view = _view_with_torrents(app, [])
    assert isinstance(view.queue_panel, QueuePanel)
    got = []
    view.queue_play_at.connect(got.append)
    view.set_queue_titles(["Ep 1", "Ep 2"])
    assert view.queue_panel.list.count() == 2
    view.queue_panel.list.setCurrentRow(1)
    view.queue_panel._on_play()
    assert got == [1]
    view.deleteLater()
