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
    assert any("fichier vidéo" in t for t in texts), texts
    dlg.deleteLater()
    dlg2.deleteLater()


def test_episode_dialog_sizes_to_content(app):
    """F11 : avec peu de fichiers, le dialog se taille au contenu (plus de grand vide sous la liste)."""
    from PySide6.QtTest import QTest

    from pitare.ui.episode_dialog import EpisodeDialog

    dlg = EpisodeDialog("S01", [{"name": "a.mkv", "size": 1}, {"name": "b.mkv", "size": 2}, {"name": "c.mkv", "size": 3}])
    dlg.show()
    QTest.qWait(50)
    assert dlg.list.count() == 3
    # borne indépendante de la police : taille au contenu (sizeHint) + régression vs l'ancienne hauteur fixe
    assert dlg.height() <= dlg.layout().sizeHint().height() + 2, f"hauteur > sizeHint (vide sous la liste): {dlg.height()}"
    assert dlg.height() < 420, f"régression hauteur fixe: {dlg.height()}"
    dlg.close()
    dlg.deleteLater()


def test_episode_dialog_caps_list_height_with_many_files(app):
    """F11 : avec beaucoup de fichiers, la liste est cappee (scroll) et le dialog <= 70% de l'ecran."""
    from PySide6.QtTest import QTest

    from pitare.ui.episode_dialog import EpisodeDialog

    files = [{"name": f"ep{i:02d}.mkv", "size": 10} for i in range(1, 31)]
    dlg = EpisodeDialog("S01", files)
    dlg.show()
    QTest.qWait(50)
    assert dlg.list.count() == 30
    assert dlg.list.maximumHeight() <= 360
    assert dlg.list.verticalScrollBar().maximum() > 0  # scroll actif
    screen_h = app.primaryScreen().availableGeometry().height()
    assert dlg.height() <= max(320, int(screen_h * 0.7)), f"dialog trop haut: {dlg.height()} (ecran {screen_h})"
    dlg.close()
    dlg.deleteLater()
