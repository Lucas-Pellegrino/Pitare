import os

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from pitare.media import video_files


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def test_video_files_filters_non_video():
    files = [
        {"name": "S01E01.mkv", "size": 1},
        {"name": "notes.txt", "size": 2},
        {"name": "S01E02.MP4", "size": 3},
        {"name": "cover.jpg", "size": 4},
    ]
    names = [f["name"] for f in video_files(files)]
    assert names == ["S01E01.mkv", "S01E02.MP4"]


def test_episode_dialog_i18n(app):
    """A9 : les libelles du dialogue (titre, compteur, sous-titre) passent par i18n."""
    from pitare.i18n import set_language, tr
    from pitare.ui.episode_dialog import EpisodeDialog

    set_language("en")
    dlg = EpisodeDialog("My Pack", [{"name": "ep1.mkv", "size": 1024}])
    texts = [w.text() for w in dlg.findChildren(QLabel)]
    assert any("video file" in t.lower() for t in texts), texts
    set_language("fr")
    dlg2 = EpisodeDialog("Mon Pack", [{"name": "ep1.mkv", "size": 1024}])
    texts = [w.text() for w in dlg2.findChildren(QLabel)]
    assert any("fichier(s) vidéo" in t for t in texts), texts
    dlg.deleteLater()
    dlg2.deleteLater()
